package com.grouplearning.backend.config;

import com.grouplearning.backend.resilience
        .DependencyCircuitBreakers;

import io.minio.MinioClient;

import okhttp3.OkHttpClient;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.concurrent.TimeUnit;

@Configuration
public class StorageConfig {

    @Bean
    public MinioClient minioClient(

            @Value("${app.storage.endpoint}")
            String endpoint,

            @Value("${app.storage.access-key}")
            String accessKey,

            @Value("${app.storage.secret-key}")
            String secretKey

    ) {

        /*
         * GSS-31: Bound individual outbound HTTP calls.
         *
         * A circuit breaker cannot interrupt an already
         * blocked network call by itself.
         */
        OkHttpClient httpClient =
                new OkHttpClient.Builder()

                        .connectTimeout(
                                2,
                                TimeUnit.SECONDS
                        )

                        .readTimeout(
                                DependencyCircuitBreakers
                                        .CALL_TIMEOUT_SECONDS,

                                TimeUnit.SECONDS
                        )

                        .writeTimeout(
                                DependencyCircuitBreakers
                                        .CALL_TIMEOUT_SECONDS,

                                TimeUnit.SECONDS
                        )

                        .callTimeout(
                                DependencyCircuitBreakers
                                        .CALL_TIMEOUT_SECONDS,

                                TimeUnit.SECONDS
                        )

                        .retryOnConnectionFailure(
                                false
                        )

                        .build();

        return MinioClient.builder()

                .endpoint(endpoint)

                .credentials(
                        accessKey,
                        secretKey
                )

                .httpClient(httpClient)

                .build();
    }
}
