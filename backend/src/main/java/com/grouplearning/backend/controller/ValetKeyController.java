package com.grouplearning.backend.controller;

import com.grouplearning.backend.dto.response.ChatMessageResponse;
import com.grouplearning.backend.service.ValetKeyService;

import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/groups/{groupId}")
public class ValetKeyController {

    private final ValetKeyService valetKeyService;

    private final SimpMessagingTemplate messagingTemplate;

    public ValetKeyController(
            ValetKeyService valetKeyService,
            SimpMessagingTemplate messagingTemplate
    ) {

        this.valetKeyService = valetKeyService;

        this.messagingTemplate = messagingTemplate;
    }

    @PostMapping("/messages/audio/uploads")
    public ResponseEntity<ValetKeyService.UploadGrant>
    issueUpload(

            @PathVariable UUID groupId,

            @AuthenticationPrincipal Jwt jwt,

            @RequestBody
            ValetKeyService.UploadRequest request
    ) {

        UUID userId = UUID.fromString(
                jwt.getSubject()
        );

        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .body(
                        valetKeyService.issueUpload(
                                groupId,
                                userId,
                                request
                        )
                );
    }

    @PostMapping(
            "/messages/audio/uploads/{uploadId}/complete"
    )
    public ResponseEntity<ChatMessageResponse>
    completeUpload(

            @PathVariable UUID groupId,

            @PathVariable UUID uploadId,

            @AuthenticationPrincipal Jwt jwt
    ) {

        UUID userId = UUID.fromString(
                jwt.getSubject()
        );

        ChatMessageResponse response =
                valetKeyService.completeUpload(
                        groupId,
                        userId,
                        uploadId
                );

        /*
         * Preserve the existing STOMP message broadcast.
         * The transactional service has completed before
         * publishing the message.
         */
        messagingTemplate.convertAndSend(
                "/topic/groups/"
                        + groupId
                        + "/messages",
                response
        );

        return ResponseEntity.status(201)
                .cacheControl(CacheControl.noStore())
                .body(response);
    }

    @GetMapping(
            "/messages/{messageId}/audio/download-url"
    )
    public ResponseEntity<ValetKeyService.DownloadGrant>
    issueDownload(

            @PathVariable UUID groupId,

            @PathVariable UUID messageId,

            @AuthenticationPrincipal Jwt jwt
    ) {

        UUID userId = UUID.fromString(
                jwt.getSubject()
        );

        return ResponseEntity.ok()
                .cacheControl(CacheControl.noStore())
                .body(
                        valetKeyService.issueDownload(
                                groupId,
                                userId,
                                messageId
                        )
                );
    }

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Map<String, Object>>
    handleInvalidRequest(
            IllegalArgumentException exception
    ) {

        return ResponseEntity.badRequest()
                .body(
                        Map.of(
                                "status", 400,
                                "message", exception.getMessage()
                        )
                );
    }

    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<Map<String, Object>>
    handleStatusException(
            ResponseStatusException exception
    ) {

        String reason = exception.getReason() == null
                ? "Valet Key request failed"
                : exception.getReason();

        return ResponseEntity
                .status(exception.getStatusCode())
                .body(
                        Map.of(
                                "status",
                                exception.getStatusCode().value(),

                                "message",
                                reason
                        )
                );
    }
}
