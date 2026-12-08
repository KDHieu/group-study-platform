package com.grouplearning.gateway.filter;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;

import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.cloud.gateway.route.Route;
import org.springframework.cloud.gateway.support.ServerWebExchangeUtils;

import org.springframework.core.Ordered;
import org.springframework.core.io.ClassPathResource;

import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;

import org.springframework.security.oauth2.jose.jws.MacAlgorithm;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;

import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;

import reactor.core.publisher.Mono;

import javax.crypto.spec.SecretKeySpec;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/**
 * GSS-30: Gateway Throttling.
 *
 * Enforces both a global request budget and an
 * identity-specific request budget before routing.
 *
 * Redis executes both checks atomically.
 *
 * Redis failure is handled using fail-closed behavior:
 * return HTTP 503 instead of bypassing the limiter.
 */
@Component
@ConditionalOnProperty(
        prefix = "app.throttling",
        name = "enabled",
        havingValue = "true"
)
public class ThrottlingFilter
        implements GlobalFilter, Ordered {

    private static final String KEY_PREFIX =
            "gss:ratelimit:{rest}:v1:";

    private static final String GLOBAL_KEY =
            KEY_PREFIX + "global";

    private static final String JWT_ISSUER =
            "https://group-study-platform.local";

    private static final Set<String> REST_ROUTES =
            Set.of(
                    "auth-service",
                    "group-service",
                    "user-service",
                    "friend-service",
                    "message-service",
                    "challenge-service"
            );

    private final ReactiveStringRedisTemplate redis;

    private final DefaultRedisScript<Long> script;

    private final NimbusJwtDecoder jwtDecoder;

    private final Policy globalPolicy;

    private final Policy userPolicy;

    private final Policy anonymousPolicy;

    private final Policy loginPolicy;

    private final Policy registerPolicy;

    private final Duration redisTimeout;

    public ThrottlingFilter(
            ReactiveStringRedisTemplate redis,

            @Value("${app.jwt.secret}")
            String jwtSecret,

            @Value("${app.throttling.global.rate}")
            int globalRate,

            @Value("${app.throttling.global.burst}")
            int globalBurst,

            @Value("${app.throttling.user.rate}")
            int userRate,

            @Value("${app.throttling.user.burst}")
            int userBurst,

            @Value("${app.throttling.anonymous.rate}")
            int anonymousRate,

            @Value("${app.throttling.anonymous.burst}")
            int anonymousBurst,

            @Value("${app.throttling.login.rate}")
            int loginRate,

            @Value("${app.throttling.login.burst}")
            int loginBurst,

            @Value("${app.throttling.register.rate}")
            int registerRate,

            @Value("${app.throttling.register.burst}")
            int registerBurst,

            @Value("${app.throttling.redis-timeout-ms}")
            long redisTimeoutMs
    ) {

        this.redis = redis;

        this.globalPolicy = new Policy(
                globalRate,
                globalBurst
        );

        this.userPolicy = new Policy(
                userRate,
                userBurst
        );

        this.anonymousPolicy = new Policy(
                anonymousRate,
                anonymousBurst
        );

        this.loginPolicy = new Policy(
                loginRate,
                loginBurst
        );

        this.registerPolicy = new Policy(
                registerRate,
                registerBurst
        );

        if (redisTimeoutMs <= 0) {

            throw new IllegalArgumentException(
                    "Redis timeout must be positive"
            );
        }

        this.redisTimeout =
                Duration.ofMillis(redisTimeoutMs);

        byte[] secretBytes =
                jwtSecret.getBytes(
                        StandardCharsets.UTF_8
                );

        if (secretBytes.length < 32) {

            throw new IllegalArgumentException(
                    "JWT secret must be at least 32 bytes"
            );
        }

        SecretKeySpec secretKey =
                new SecretKeySpec(
                        secretBytes,
                        "HmacSHA256"
                );

        /*
         * Local HS256 verification.
         *
         * Uses the same issuer and signing algorithm
         * as the existing backend.
         *
         * This decoder does not make network requests.
         */
        this.jwtDecoder =
                NimbusJwtDecoder
                        .withSecretKey(secretKey)
                        .macAlgorithm(MacAlgorithm.HS256)
                        .build();

        this.jwtDecoder.setJwtValidator(
                JwtValidators.createDefaultWithIssuer(
                        JWT_ISSUER
                )
        );

        this.script = new DefaultRedisScript<>();

        this.script.setLocation(
                new ClassPathResource(
                        "scripts/token_bucket.lua"
                )
        );

        this.script.setResultType(
                Long.class
        );
    }

    @Override
    public int getOrder() {

        /*
         * Execute before forwarding the request
         * to the backend.
         */
        return -100;
    }

    @Override
    public Mono<Void> filter(
            ServerWebExchange exchange,
            GatewayFilterChain chain
    ) {

        Route route = exchange.getAttribute(
                ServerWebExchangeUtils.GATEWAY_ROUTE_ATTR
        );

        /*
         * Only throttle the existing REST routes.
         *
         * OPTIONS requests, WebSocket traffic and
         * local actuator endpoints are not included.
         */
        if (route == null
                || !REST_ROUTES.contains(route.getId())
                || HttpMethod.OPTIONS.equals(
                exchange.getRequest().getMethod()
        )) {

            return chain.filter(exchange);
        }

        Identity identity = resolveIdentity(
                exchange,
                route
        );

        List<String> keys = List.of(
                GLOBAL_KEY,
                KEY_PREFIX + identity.key()
        );

        List<String> arguments = List.of(
                String.valueOf(
                        globalPolicy.rate()
                ),
                String.valueOf(
                        globalPolicy.burst()
                ),
                String.valueOf(
                        identity.policy().rate()
                ),
                String.valueOf(
                        identity.policy().burst()
                )
        );

        /*
         * Handle only Redis/script errors here.
         *
         * Do not convert errors produced by the
         * original downstream service into limiter errors.
         */
        Mono<Long> decision = redis
                .execute(
                        script,
                        keys,
                        arguments
                )
                .next()
                .switchIfEmpty(
                        Mono.error(
                                new IllegalStateException(
                                        "Empty rate limiter result"
                                )
                        )
                )
                .timeout(redisTimeout)
                .onErrorReturn(-1L);

        return decision.flatMap(result -> {

            if (result == 0L) {

                return chain.filter(exchange);
            }

            if (result > 0L) {

                long retryAfterSeconds = Math.max(
                        1L,
                        (result + 999L) / 1000L
                );

                return reject(
                        exchange,
                        HttpStatus.TOO_MANY_REQUESTS,
                        "Too many requests",
                        retryAfterSeconds
                );
            }

            return reject(
                    exchange,
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "Rate limiting temporarily unavailable",
                    1L
            );
        });
    }

    private Identity resolveIdentity(
            ServerWebExchange exchange,
            Route route
    ) {

        String ip = clientIp(exchange);

        /*
         * Login and registration are rate limited by
         * IP regardless of any supplied JWT.
         */
        if ("auth-service".equals(route.getId())
                && HttpMethod.POST.equals(
                exchange.getRequest().getMethod()
        )) {

            String path = exchange
                    .getRequest()
                    .getURI()
                    .getPath()
                    .replaceAll(";[^/]*", "");

            if (path.startsWith(
                    "/api/auth/register"
            )) {

                return new Identity(
                        "register:" + ip,
                        registerPolicy
                );
            }

            return new Identity(
                    "login:" + ip,
                    loginPolicy
            );
        }

        String userId = verifiedUserId(exchange);

        if (userId != null) {

            return new Identity(
                    "user:" + userId,
                    userPolicy
            );
        }

        /*
         * Missing, expired or invalidly signed tokens
         * do not receive an authenticated-user bucket.
         *
         * Backend remains responsible for actual
         * authentication and authorization responses.
         */
        return new Identity(
                "anonymous:" + ip,
                anonymousPolicy
        );
    }

    private String verifiedUserId(
            ServerWebExchange exchange
    ) {

        String authorization =
                exchange.getRequest()
                        .getHeaders()
                        .getFirst(
                                HttpHeaders.AUTHORIZATION
                        );

        if (authorization == null
                || authorization.length() <= 7
                || !authorization.regionMatches(
                true,
                0,
                "Bearer ",
                0,
                7
        )) {

            return null;
        }

        String token =
                authorization.substring(7).trim();

        if (token.isEmpty()
                || token.length() > 8192) {

            return null;
        }

        try {

            Jwt jwt = jwtDecoder.decode(token);

            if (jwt.getExpiresAt() == null
                    || jwt.getSubject() == null) {

                return null;
            }

            /*
             * Enforce the actual UUID identity format
             * used by the existing backend.
             */
            return UUID.fromString(
                    jwt.getSubject()
            ).toString();

        } catch (JwtException
                 | IllegalArgumentException exception) {

            return null;
        }
    }

    private String clientIp(
            ServerWebExchange exchange
    ) {

        /*
         * Do not trust a client-provided X-Forwarded-For
         * header. The deployment currently has no
         * configured trusted reverse-proxy boundary.
         */
        InetSocketAddress address =
                exchange.getRequest()
                        .getRemoteAddress();

        if (address == null) {

            return "unknown";
        }

        if (address.getAddress() == null) {

            return address.getHostString();
        }

        return address.getAddress()
                .getHostAddress();
    }

    private Mono<Void> reject(
            ServerWebExchange exchange,
            HttpStatus status,
            String message,
            long retryAfterSeconds
    ) {

        exchange.getResponse().setStatusCode(
                status
        );

        HttpHeaders headers =
                exchange.getResponse().getHeaders();

        headers.setContentType(
                MediaType.APPLICATION_JSON
        );

        headers.set(
                HttpHeaders.RETRY_AFTER,
                String.valueOf(retryAfterSeconds)
        );

        headers.set(
                HttpHeaders.CACHE_CONTROL,
                "no-store"
        );

        String body =
                "{\"message\":\""
                        + message
                        + "\"}";

        byte[] bytes =
                body.getBytes(
                        StandardCharsets.UTF_8
                );

        headers.setContentLength(
                bytes.length
        );

        return exchange.getResponse()
                .writeWith(
                        Mono.just(
                                exchange.getResponse()
                                        .bufferFactory()
                                        .wrap(bytes)
                        )
                );
    }

    private record Identity(
            String key,
            Policy policy
    ) {
    }

    private record Policy(
            int rate,
            int burst
    ) {

        private Policy {

            if (rate <= 0 || burst <= 0) {

                throw new IllegalArgumentException(
                        "Rate and burst must be positive"
                );
            }
        }
    }
}
