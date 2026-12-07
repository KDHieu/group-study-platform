package com.grouplearning.backend.cache;

import com.grouplearning.backend.dto.response.FriendResponse;
import com.grouplearning.backend.dto.response.GroupResponse;
import com.grouplearning.backend.dto.response.TodayChallengeResponse;
import com.grouplearning.backend.dto.response.UserProfileResponse;
import com.grouplearning.backend.dto.response.UserSearchResponse;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;

import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import tools.jackson.databind.JavaType;
import tools.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

/**
 * GSS-29: Cache-Aside pattern.
 *
 * Read:
 *     1. Look up a cached DTO in Redis.
 *     2. On a miss, invoke the original service.
 *     3. Cache the successful service result.
 *
 * Write:
 *     1. Execute the original transactional operation.
 *     2. Invalidate related cache generations after commit.
 *
 * PostgreSQL remains the authoritative data store.
 *
 * Generation-based invalidation is designed for the
 * current single-business-backend architecture.
 */
@Aspect
@Order(Ordered.HIGHEST_PRECEDENCE + 100)
public class CacheAsideAspect {

    private static final String KEY_PREFIX =
            "gss:cache:v1:";

    private static final ZoneId APPLICATION_ZONE =
            ZoneId.of("Asia/Ho_Chi_Minh");

    private static final int MAX_CACHEABLE_PAGE_SIZE = 100;

    private static final int MAX_QUERY_LENGTH = 128;

    private static final int MAX_VALUE_LENGTH =
            256 * 1024;

    private final StringRedisTemplate redis;

    private final ObjectMapper mapper;

    private final Map<Scope, AtomicReference<String>>
            generations = new EnumMap<>(Scope.class);

    public CacheAsideAspect(
            StringRedisTemplate redis,
            ObjectMapper mapper
    ) {
        this.redis = redis;
        this.mapper = mapper;

        /*
         * A new process receives fresh generations.
         *
         * Cached entries from a previous backend
         * process cannot accidentally become valid.
         */
        for (Scope scope : Scope.values()) {

            generations.put(
                    scope,
                    new AtomicReference<>(
                            UUID.randomUUID().toString()
                    )
            );
        }
    }

    /*
     * Only explicitly selected service methods
     * are eligible for caching.
     *
     * Authorization at the controller/security layer
     * continues to run before reaching these methods.
     */

    @Around(
            "execution(* com.grouplearning.backend.service.UserService.getProfile(..))"
                    + " || execution(* com.grouplearning.backend.service.UserService.searchUsers(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.getGroups(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.getMyGroups(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.getGroupById(java.util.UUID, java.util.UUID))"
                    + " || execution(* com.grouplearning.backend.service.FriendService.getFriends(..))"
                    + " || execution(* com.grouplearning.backend.service.DailyChallengeService.getTodayChallenge(..))"
    )
    public Object cacheRead(
            ProceedingJoinPoint joinPoint
    ) throws Throwable {

        /*
         * Do not cache data read inside an already
         * active transaction.
         *
         * It may contain uncommitted changes.
         */
        if (TransactionSynchronizationManager
                .isActualTransactionActive()) {

            return joinPoint.proceed();
        }

        String operation =
                joinPoint.getSignature().getName();

        Plan plan = planFor(operation);

        if (plan == null) {
            return joinPoint.proceed();
        }

        Object[] arguments = joinPoint.getArgs();

        Pageable pageable = findPageable(arguments);

        if (plan.kind() == Kind.PAGE
                && !cacheablePage(pageable)) {

            return joinPoint.proceed();
        }

        LocalDate challengeDate =
                plan.scope() == Scope.CHALLENGES
                        ? LocalDate.now(APPLICATION_ZONE)
                        : null;

        String generation =
                generations.get(plan.scope()).get();

        String key;

        try {

            key = createKey(
                    operation,
                    plan.scope(),
                    generation,
                    arguments,
                    challengeDate
            );

        } catch (RuntimeException exception) {

            return joinPoint.proceed();
        }

        if (key == null) {

            return joinPoint.proceed();
        }

        /*
         * STEP 1: CACHE LOOKUP
         *
         * On Redis connection/serialization failure,
         * fall back to the original service.
         */
        String cached;

        try {

            cached = redis
                    .opsForValue()
                    .get(key);

        } catch (RuntimeException exception) {

            return joinPoint.proceed();
        }

        /*
         * STEP 2: CACHE HIT
         */
        if (cached != null) {

            try {

                Object decoded = decode(
                        cached,
                        plan,
                        pageable
                );

                if (decoded != null) {

                    return decoded;
                }

            } catch (RuntimeException exception) {

                /*
                 * Invalid or incompatible cache entry.
                 * Treat it as a cache miss.
                 */
            }
        }

        /*
         * STEP 3: CACHE MISS
         *
         * Execute the original transactional service.
         * Any business exception is propagated normally.
         */
        Object result = joinPoint.proceed();

        if (result == null) {

            return null;
        }

        /*
         * Avoid caching a result under yesterday's key
         * when execution crosses midnight.
         */
        if (result instanceof TodayChallengeResponse response
                && challengeDate != null
                && !challengeDate.equals(
                response.challengeDate()
        )) {

            return result;
        }

        /*
         * If a concurrent write invalidated the scope
         * while this read was executing, do not cache
         * its potentially outdated result.
         */
        if (!generation.equals(
                generations.get(plan.scope()).get()
        )) {

            return result;
        }

        /*
         * STEP 4: POPULATE CACHE
         */
        try {

            String encoded = encode(
                    result,
                    plan
            );

            if (encoded != null
                    && encoded.length()
                    <= MAX_VALUE_LENGTH) {

                redis.opsForValue().set(
                        key,
                        encoded,
                        plan.ttl()
                );
            }

        } catch (RuntimeException exception) {

            /*
             * Cache population is best effort.
             *
             * A cache failure must not change
             * the successful business response.
             */
        }

        return result;
    }

    /*
     * Intercept operations that can change cached data.
     *
     * This advice has a higher precedence than the
     * standard transaction interceptor, allowing
     * invalidation after a successful service commit.
     */

    @Around(
            "execution(* com.grouplearning.backend.service.AuthService.register(..))"

                    + " || execution(* com.grouplearning.backend.service.UserService.updateProfile(..))"
                    + " || execution(* com.grouplearning.backend.service.UserService.updateAvatar(..))"

                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.createGroup(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.deleteGroup(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.joinGroup(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.approveJoinRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.rejectJoinRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.StudyGroupService.leaveGroup(..))"

                    + " || execution(* com.grouplearning.backend.service.FriendService.sendRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.FriendService.acceptRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.FriendService.rejectRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.FriendService.cancelRequest(..))"
                    + " || execution(* com.grouplearning.backend.service.FriendService.removeFriend(..))"

                    + " || execution(* com.grouplearning.backend.service.DailyChallengeService.submitTodayChallenge(..))"
    )
    public Object invalidateAfterWrite(
            ProceedingJoinPoint joinPoint
    ) throws Throwable {

        String operation =
                joinPoint.getSignature().getName();

        Object result = joinPoint.proceed();

        Scope[] scopes = switch (operation) {

            case "register" -> new Scope[]{
                    Scope.USERS
            };

            case "updateProfile",
                 "updateAvatar" -> new Scope[]{
                    Scope.PROFILES,
                    Scope.USERS,
                    Scope.FRIENDS
            };

            case "createGroup",
                 "deleteGroup",
                 "joinGroup",
                 "approveJoinRequest",
                 "rejectJoinRequest",
                 "leaveGroup" -> new Scope[]{
                    Scope.GROUPS
            };

            case "sendRequest",
                 "acceptRequest",
                 "rejectRequest",
                 "cancelRequest",
                 "removeFriend" -> new Scope[]{
                    Scope.FRIENDS
            };

            case "submitTodayChallenge" -> new Scope[]{
                    Scope.CHALLENGES
            };

            default -> new Scope[0];
        };

        invalidateAfterCommit(scopes);

        return result;
    }

    private void invalidateAfterCommit(
            Scope... scopes
    ) {

        if (TransactionSynchronizationManager
                .isActualTransactionActive()
                && TransactionSynchronizationManager
                .isSynchronizationActive()) {

            /*
             * Handle a service invoked inside an outer
             * transaction. Invalidate only when that
             * transaction commits successfully.
             */
            TransactionSynchronizationManager
                    .registerSynchronization(
                            new TransactionSynchronization() {

                                @Override
                                public void afterCommit() {

                                    invalidate(scopes);
                                }
                            }
                    );

            return;
        }

        invalidate(scopes);
    }

    private void invalidate(
            Scope... scopes
    ) {

        /*
         * Rotate the generation instead of scanning
         * Redis or deleting all matching keys.
         *
         * Old entries become unreachable and are
         * removed automatically by TTL or eviction.
         *
         * This remains effective even if Redis
         * is temporarily unavailable.
         */
        for (Scope scope : scopes) {

            generations
                    .get(scope)
                    .set(
                            UUID.randomUUID().toString()
                    );
        }
    }

    private Plan planFor(String operation) {

        return switch (operation) {

            case "getProfile" -> new Plan(
                    Scope.PROFILES,
                    Kind.SINGLE,
                    UserProfileResponse.class,
                    Duration.ofSeconds(120)
            );

            case "searchUsers" -> new Plan(
                    Scope.USERS,
                    Kind.PAGE,
                    UserSearchResponse.class,
                    Duration.ofSeconds(60)
            );

            case "getGroups",
                 "getMyGroups" -> new Plan(
                    Scope.GROUPS,
                    Kind.PAGE,
                    GroupResponse.class,
                    Duration.ofSeconds(60)
            );

            case "getGroupById" -> new Plan(
                    Scope.GROUPS,
                    Kind.SINGLE,
                    GroupResponse.class,
                    Duration.ofSeconds(120)
            );

            case "getFriends" -> new Plan(
                    Scope.FRIENDS,
                    Kind.LIST,
                    FriendResponse.class,
                    Duration.ofSeconds(60)
            );

            case "getTodayChallenge" -> new Plan(
                    Scope.CHALLENGES,
                    Kind.SINGLE,
                    TodayChallengeResponse.class,
                    Duration.ofSeconds(120)
            );

            default -> null;
        };
    }

    private String createKey(
            String operation,
            Scope scope,
            String generation,
            Object[] arguments,
            LocalDate challengeDate
    ) {

        List<Object> parts =
                new ArrayList<>();

        if (challengeDate != null) {

            parts.add(
                    challengeDate.toString()
            );
        }

        for (Object argument : arguments) {

            if (argument instanceof UUID uuid) {

                parts.add(
                        uuid.toString()
                );

            } else if (argument instanceof Pageable pageable) {

                List<Object> sortOrders =
                        new ArrayList<>();

                pageable.getSort().forEach(order ->
                        sortOrders.add(
                                List.of(
                                        order.getProperty(),
                                        order.getDirection().name(),
                                        order.isIgnoreCase(),
                                        order.getNullHandling().name()
                                )
                        )
                );

                parts.add(
                        List.of(
                                pageable.getPageNumber(),
                                pageable.getPageSize(),
                                sortOrders
                        )
                );

            } else if (argument instanceof String value) {

                if (value.length()
                        > MAX_QUERY_LENGTH) {

                    return null;
                }

                /*
                 * Preserve query contents to avoid
                 * merging potentially distinct queries.
                 */
                parts.add(value);

            } else if (argument == null) {

                parts.add(null);

            } else {

                /*
                 * Unsupported parameter type.
                 * Do not construct an ambiguous key.
                 */
                return null;
            }
        }

        String fingerprint = sha256(
                mapper.writeValueAsString(parts)
        );

        return KEY_PREFIX
                + scope.name().toLowerCase(
                java.util.Locale.ROOT
        )
                + ":"
                + generation
                + ":"
                + operation
                + ":"
                + fingerprint;
    }

    private String encode(
            Object result,
            Plan plan
    ) {

        if (plan.kind() == Kind.PAGE) {

            Page<?> page = (Page<?>) result;

            PageSnapshot<?> snapshot =
                    new PageSnapshot<>(
                            page.getContent(),
                            page.getTotalElements()
                    );

            return mapper.writeValueAsString(
                    snapshot
            );
        }

        return mapper.writeValueAsString(
                result
        );
    }

    private Object decode(
            String cached,
            Plan plan,
            Pageable pageable
    ) {

        return switch (plan.kind()) {

            case SINGLE -> mapper.readValue(
                    cached,
                    plan.elementType()
            );

            case LIST -> {

                JavaType type =
                        mapper.getTypeFactory()
                                .constructCollectionType(
                                        List.class,
                                        plan.elementType()
                                );

                yield mapper.readValue(
                        cached,
                        type
                );
            }

            case PAGE -> {

                JavaType type =
                        mapper.getTypeFactory()
                                .constructParametricType(
                                        PageSnapshot.class,
                                        plan.elementType()
                                );

                PageSnapshot<?> snapshot =
                        mapper.readValue(
                                cached,
                                type
                        );

                if (snapshot == null
                        || snapshot.content() == null) {

                    yield null;
                }

                yield new PageImpl<>(
                        snapshot.content(),
                        pageable,
                        snapshot.totalElements()
                );
            }
        };
    }

    private Pageable findPageable(
            Object[] arguments
    ) {

        for (Object argument : arguments) {

            if (argument instanceof Pageable pageable) {

                return pageable;
            }
        }

        return null;
    }

    private boolean cacheablePage(
            Pageable pageable
    ) {

        return pageable != null
                && pageable.isPaged()
                && pageable.getPageSize()
                <= MAX_CACHEABLE_PAGE_SIZE;
    }

    private static String sha256(String value) {

        try {

            MessageDigest digest =
                    MessageDigest.getInstance(
                            "SHA-256"
                    );

            byte[] bytes = digest.digest(
                    value.getBytes(
                            StandardCharsets.UTF_8
                    )
            );

            return HexFormat.of()
                    .formatHex(bytes);

        } catch (NoSuchAlgorithmException exception) {

            throw new IllegalStateException(
                    "SHA-256 is unavailable",
                    exception
            );
        }
    }

    private enum Scope {

        PROFILES,

        USERS,

        GROUPS,

        FRIENDS,

        CHALLENGES
    }

    private enum Kind {

        SINGLE,

        LIST,

        PAGE
    }

    private record Plan(
            Scope scope,
            Kind kind,
            Class<?> elementType,
            Duration ttl
    ) {
    }

    public record PageSnapshot<T>(
            List<T> content,
            long totalElements
    ) {
    }
}
