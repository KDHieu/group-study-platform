package com.grouplearning.backend.security;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
class HealthEndpointTest {

    @Autowired
    private MockMvc mockMvc;

    /*
     * GSS-28: Verify that the external monitoring
     * agent can access the liveness endpoint
     * without an authentication token.
     */
    @Test
    void liveness_shouldBeAccessibleWithoutJwt()
            throws Exception {

        mockMvc.perform(
                        get("/actuator/health/liveness")
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.status").value("UP")
                );
    }

    /*
     * Readiness includes the PostgreSQL
     * health indicator.
     */
    @Test
    void readiness_shouldBeUpWhenDatabaseIsAvailable()
            throws Exception {

        mockMvc.perform(
                        get("/actuator/health/readiness")
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.status").value("UP")
                );
    }

    /*
     * Public health endpoints must not disclose
     * database configuration or component details.
     */
    @Test
    void health_shouldNotExposeInternalDetails()
            throws Exception {

        mockMvc.perform(
                        get("/actuator/health")
                )
                .andExpect(status().isOk())
                .andExpect(
                        jsonPath("$.status").value("UP")
                )
                .andExpect(
                        jsonPath("$.components").doesNotExist()
                )
                .andExpect(
                        jsonPath("$.details").doesNotExist()
                );
    }

    /*
     * Exposing health endpoints must not
     * weaken existing business API security.
     */
    @Test
    void protectedBusinessApi_shouldStillRequireJwt()
            throws Exception {

        mockMvc.perform(
                        get("/api/auth/me")
                )
                .andExpect(status().isUnauthorized());
    }
}
