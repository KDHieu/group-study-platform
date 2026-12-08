package com.grouplearning.backend.resilience;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.concurrent.Semaphore;
import java.util.regex.Pattern;

/**
 * GSS-32: Semaphore Bulkhead.
 *
 * Separate concurrency budgets protect synchronous
 * media-related read requests.
 *
 * Requests exceeding the corresponding budget are
 * rejected immediately instead of waiting for a permit.
 */
@Component
@Order(Ordered.LOWEST_PRECEDENCE)
@ConditionalOnProperty(
        prefix = "app.bulkhead",
        name = "enabled",
        havingValue = "true",
        matchIfMissing = true
)
public class DependencyBulkheadFilter
        extends OncePerRequestFilter {

    private static final Pattern AVATAR_PATH =
            Pattern.compile(
                    "^/api/users/[^/]+/avatar$"
            );

    private static final Pattern CALL_ROOMS_PATH =
            Pattern.compile(
                    "^/api/groups/[^/]+/call-rooms$"
            );

    private final Semaphore minioPermits;

    private final Semaphore livekitPermits;

    public DependencyBulkheadFilter(

            @Value("${app.bulkhead.minio-permits:4}")
            int minioLimit,

            @Value("${app.bulkhead.livekit-permits:4}")
            int livekitLimit

    ) {

        if (minioLimit < 1 || livekitLimit < 1) {

            throw new IllegalArgumentException(
                    "Bulkhead permit limits must be positive"
            );
        }

        this.minioPermits =
                new Semaphore(minioLimit);

        this.livekitPermits =
                new Semaphore(livekitLimit);
    }

    private record Bulkhead(

            String name,

            Semaphore semaphore

    ) {
    }

    private Bulkhead resolveBulkhead(
            HttpServletRequest request
    ) {

        if (!"GET".equals(request.getMethod())) {
            return null;
        }

        String path = request
                .getRequestURI()
                .substring(
                        request.getContextPath().length()
                );

        if (AVATAR_PATH.matcher(path).matches()) {

            return new Bulkhead(
                    "minio",
                    minioPermits
            );
        }

        if (CALL_ROOMS_PATH.matcher(path).matches()) {

            return new Bulkhead(
                    "livekit",
                    livekitPermits
            );
        }

        return null;
    }

    @Override
    protected void doFilterInternal(

            HttpServletRequest request,

            HttpServletResponse response,

            FilterChain filterChain

    ) throws ServletException, IOException {

        Bulkhead bulkhead =
                resolveBulkhead(request);

        if (bulkhead == null) {

            filterChain.doFilter(
                    request,
                    response
            );

            return;
        }

        /*
         * Never wait for an available permit.
         *
         * Waiting would occupy a servlet worker
         * thread and weaken resource isolation.
         */
        if (!bulkhead.semaphore().tryAcquire()) {

            reject(
                    response,
                    bulkhead.name()
            );

            return;
        }

        try {

            filterChain.doFilter(
                    request,
                    response
            );

        } finally {

            /*
             * Release permits after both successful
             * and exceptional request completion.
             */
            bulkhead.semaphore().release();
        }
    }

    private void reject(

            HttpServletResponse response,

            String dependency

    ) throws IOException {

        response.setStatus(
                HttpServletResponse
                        .SC_SERVICE_UNAVAILABLE
        );

        response.setContentType(
                "application/json"
        );

        response.setCharacterEncoding(
                "UTF-8"
        );

        response.setHeader(
                "Retry-After",
                "1"
        );

        response.setHeader(
                "Cache-Control",
                "no-store"
        );

        response.setHeader(
                "X-GSS-Bulkhead",
                dependency
        );

        response.getWriter().write(

                """
                {
                    "status": 503,
                    "error": "Service Unavailable",
                    "message": "Dependency concurrency limit reached",
                    "dependency": "%s"
                }
                """.formatted(dependency)
        );
    }
}
