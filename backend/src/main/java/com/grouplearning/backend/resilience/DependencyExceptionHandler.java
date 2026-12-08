package com.grouplearning.backend.resilience;

import com.grouplearning.backend.dto.response.ErrorResponse;

import com.grouplearning.backend.resilience
        .DependencyCircuitBreakers.DependencyUnavailableException;

import jakarta.servlet.http.HttpServletRequest;

import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import java.time.Instant;
import java.util.Map;

/**
 * GSS-31: Return explicit HTTP 503 responses
 * when an external storage dependency is unavailable.
 */
@RestControllerAdvice
@Order(Ordered.HIGHEST_PRECEDENCE)
public class DependencyExceptionHandler {

    @ExceptionHandler(
            DependencyUnavailableException.class
    )
    public ResponseEntity<ErrorResponse>
    handleDependencyUnavailable(
            DependencyUnavailableException exception,
            HttpServletRequest request
    ) {

        ErrorResponse response =
                new ErrorResponse(
                        Instant.now(),

                        HttpStatus
                                .SERVICE_UNAVAILABLE
                                .value(),

                        HttpStatus
                                .SERVICE_UNAVAILABLE
                                .getReasonPhrase(),

                        exception.getMessage(),

                        request.getRequestURI(),

                        Map.of()
                );

        return ResponseEntity

                .status(
                        HttpStatus.SERVICE_UNAVAILABLE
                )

                .header(
                        HttpHeaders.RETRY_AFTER,
                        String.valueOf(
                                exception.isCircuitOpen()

                                        ? DependencyCircuitBreakers
                                        .OPEN_DURATION_SECONDS

                                        : 1
                        )
                )

                .header(
                        HttpHeaders.CACHE_CONTROL,
                        "no-store"
                )

                .body(response);
    }
}
