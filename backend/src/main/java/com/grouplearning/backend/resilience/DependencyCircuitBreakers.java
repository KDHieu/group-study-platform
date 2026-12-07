package com.grouplearning.backend.resilience;

import io.github.resilience4j.circuitbreaker.CallNotPermittedException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;

import io.minio.errors.ErrorResponseException;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.Set;
import java.util.concurrent.Callable;

/**
 * GSS-31: Independent circuit breakers for external
 * dependencies.
 *
 * The MinIO and LiveKit breakers share configuration
 * but maintain completely independent states,
 * sliding windows and failure statistics.
 */
@Component
public class DependencyCircuitBreakers {

    private static final Logger log =
            LoggerFactory.getLogger(
                    DependencyCircuitBreakers.class
            );

    public static final int CALL_TIMEOUT_SECONDS = 3;

    public static final int OPEN_DURATION_SECONDS = 10;

    private static final Set<String>
            IGNORED_STORAGE_ERROR_CODES = Set.of(
            "NoSuchKey",
            "NoSuchObject",
            "NoSuchBucket",
            "InvalidArgument",
            "InvalidObjectName",
            "InvalidBucketName"
    );

    private final boolean enabled;

    private final CircuitBreaker minioBreaker;

    private final CircuitBreaker liveKitBreaker;

    public DependencyCircuitBreakers(
            @Value("${app.resilience.circuit-breaker.enabled:true}")
            boolean enabled
    ) {

        this.enabled = enabled;

        CircuitBreakerConfig commonConfig =
                CircuitBreakerConfig.custom()

                        .slidingWindowType(
                                CircuitBreakerConfig
                                        .SlidingWindowType
                                        .COUNT_BASED
                        )

                        .slidingWindowSize(10)

                        .minimumNumberOfCalls(5)

                        .failureRateThreshold(50.0f)

                        .slowCallDurationThreshold(
                                Duration.ofSeconds(2)
                        )

                        .slowCallRateThreshold(50.0f)

                        .waitDurationInOpenState(
                                Duration.ofSeconds(
                                        OPEN_DURATION_SECONDS
                                )
                        )

                        .permittedNumberOfCallsInHalfOpenState(
                                3
                        )

                        .maxWaitDurationInHalfOpenState(
                                Duration.ofSeconds(15)
                        )

                        .automaticTransitionFromOpenToHalfOpenEnabled(
                                false
                        )

                        .ignoreException(
                                DependencyCircuitBreakers
                                        ::isIgnoredFailure
                        )

                        .build();

        this.minioBreaker =
                CircuitBreaker.of(
                        "minio",
                        commonConfig
                );

        this.liveKitBreaker =
                CircuitBreaker.of(
                        "livekit",
                        commonConfig
                );

        registerEvents(minioBreaker);

        registerEvents(liveKitBreaker);
    }

    private void registerEvents(
            CircuitBreaker breaker
    ) {

        breaker.getEventPublisher()
                .onStateTransition(event -> {

                    log.warn(
                            "CB_STATE name={} from={} to={}",
                            breaker.getName(),

                            event.getStateTransition()
                                    .getFromState(),

                            event.getStateTransition()
                                    .getToState()
                    );
                });

        /*
         * Avoid writing a warning for every rejected
         * request during an extended dependency outage.
         */
        breaker.getEventPublisher()
                .onCallNotPermitted(event -> {

                    log.debug(
                            "CB_REJECT name={}",
                            breaker.getName()
                    );
                });
    }

    /**
     * Execute a storage operation.
     *
     * Dependency failures and open-circuit rejections
     * are converted into a dedicated exception
     * handled by the REST exception advice.
     */
    public <T> T minio(
            Callable<T> operation
    ) {

        try {

            if (!enabled) {

                return operation.call();
            }

            return minioBreaker.executeCallable(
                    operation
            );

        } catch (CallNotPermittedException exception) {

            throw new DependencyUnavailableException(
                    "minio",
                    true,
                    exception
            );

        } catch (Exception exception) {

            if (isIgnoredFailure(exception)) {

                if (exception instanceof RuntimeException runtime) {

                    throw runtime;
                }

                throw new IllegalStateException(
                        "Storage operation failed",
                        exception
                );
            }

            throw new DependencyUnavailableException(
                    "minio",
                    false,
                    exception
            );
        }
    }

    /**
     * Execute a LiveKit operation.
     *
     * The calling service preserves the existing
     * participant-presence fallback.
     */
    public <T> T liveKit(
            Callable<T> operation
    ) throws Exception {

        if (!enabled) {

            return operation.call();
        }

        return liveKitBreaker.executeCallable(
                operation
        );
    }

    public CircuitBreaker.State minioState() {

        return minioBreaker.getState();
    }

    public CircuitBreaker.State liveKitState() {

        return liveKitBreaker.getState();
    }

    private static boolean isIgnoredFailure(
            Throwable throwable
    ) {

        Throwable current = throwable;

        while (current != null) {

            /*
             * Invalid input is not evidence of an
             * unavailable external dependency.
             */
            if (current instanceof IllegalArgumentException) {

                return true;
            }

            if (current instanceof ErrorResponseException storageError
                    && storageError.errorResponse() != null) {

                String code =
                        storageError.errorResponse().code();

                if (code != null
                        && IGNORED_STORAGE_ERROR_CODES.contains(code)) {

                    return true;
                }
            }

            Throwable cause = current.getCause();

            if (cause == current) {

                break;
            }

            current = cause;
        }

        return false;
    }

    public static class DependencyUnavailableException
            extends RuntimeException {

        private final String dependency;

        private final boolean circuitOpen;

        public DependencyUnavailableException(
                String dependency,
                boolean circuitOpen,
                Throwable cause
        ) {

            super(
                    circuitOpen
                            ? "Storage circuit is open"
                            : "Storage temporarily unavailable",
                    cause
            );

            this.dependency = dependency;

            this.circuitOpen = circuitOpen;
        }

        public String getDependency() {

            return dependency;
        }

        public boolean isCircuitOpen() {

            return circuitOpen;
        }
    }
}
