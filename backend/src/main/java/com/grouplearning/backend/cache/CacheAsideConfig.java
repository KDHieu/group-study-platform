package com.grouplearning.backend.cache;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.EnableAspectJAutoProxy;
import org.springframework.data.redis.core.StringRedisTemplate;

import tools.jackson.databind.ObjectMapper;

@Configuration(proxyBeanMethods = false)
@EnableAspectJAutoProxy(proxyTargetClass = true)
@ConditionalOnProperty(
        prefix = "app.cache",
        name = "enabled",
        havingValue = "true"
)
public class CacheAsideConfig {

    @Bean
    public CacheAsideAspect cacheAsideAspect(
            StringRedisTemplate redis,
            ObjectMapper objectMapper
    ) {

        return new CacheAsideAspect(
                redis,
                objectMapper
        );
    }
}
