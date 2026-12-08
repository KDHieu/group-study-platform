package com.grouplearning.backend.service;

import com.grouplearning.backend.dto.response.ChatMessageResponse;
import com.grouplearning.backend.dto.response.ChatSenderResponse;
import com.grouplearning.backend.entity.ChatMessage;
import com.grouplearning.backend.entity.ChatMessageType;
import com.grouplearning.backend.entity.StudyGroup;
import com.grouplearning.backend.entity.User;
import com.grouplearning.backend.exception.ForbiddenException;
import com.grouplearning.backend.exception.NotFoundException;
import com.grouplearning.backend.repository.ChatMessageRepository;
import com.grouplearning.backend.repository.GroupMemberRepository;
import com.grouplearning.backend.repository.StudyGroupRepository;
import com.grouplearning.backend.repository.UserRepository;

import io.minio.BucketExistsArgs;
import io.minio.CopyObjectArgs;
import io.minio.CopySource;
import io.minio.GetPresignedObjectUrlArgs;
import io.minio.MakeBucketArgs;
import io.minio.MinioClient;
import io.minio.RemoveObjectArgs;
import io.minio.StatObjectArgs;
import io.minio.StatObjectResponse;
import io.minio.errors.ErrorResponseException;
import io.minio.http.Method;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class ValetKeyService {

    private static final Logger log =
            LoggerFactory.getLogger(ValetKeyService.class);

    private static final int URL_TTL_SECONDS = 120;

    private static final long MAX_AUDIO_SIZE =
            10L * 1024 * 1024;

    private static final int MAX_DURATION_MS =
            5 * 60 * 1000;

    private static final int MAX_PENDING_UPLOADS = 4096;

    private static final Map<String, String> AUDIO_TYPES =
            Map.of(
                    "audio/webm", ".webm",
                    "audio/ogg", ".ogg",
                    "audio/mpeg", ".mp3",
                    "audio/mp4", ".m4a"
            );

    private final MinioClient storage;

    private final MinioClient signer;

    private final String bucket;

    private final StudyGroupRepository groups;

    private final GroupMemberRepository members;

    private final UserRepository users;

    private final ChatMessageRepository messages;

    private final Map<UUID, UploadTicket> pending =
            new ConcurrentHashMap<>();

    public ValetKeyService(
            MinioClient storage,

            StudyGroupRepository groups,

            GroupMemberRepository members,

            UserRepository users,

            ChatMessageRepository messages,

            @Value("${app.storage.bucket}")
            String bucket,

            @Value("${app.storage.access-key}")
            String accessKey,

            @Value("${app.storage.secret-key}")
            String secretKey,

            @Value("${MINIO_PUBLIC_ENDPOINT:http://localhost:9000}")
            String publicEndpoint
    ) {

        this.storage = storage;

        this.groups = groups;
        this.members = members;
        this.users = users;
        this.messages = messages;

        this.bucket = bucket;

        /*
         * Internal storage operations use the existing
         * MinIO client.
         *
         * Signed URLs use the externally reachable
         * endpoint. Do not rewrite the host after signing.
         */
        this.signer = MinioClient.builder()
                .endpoint(publicEndpoint)
                .credentials(accessKey, secretKey)
                .build();
    }

    public record UploadRequest(
            String contentType,
            long size,
            int durationMs
    ) {
    }

    public record UploadGrant(
            UUID uploadId,
            String url,
            String method,
            String contentType,
            int expiresInSeconds
    ) {
    }

    public record DownloadGrant(
            String url,
            String method,
            int expiresInSeconds
    ) {
    }

    private record UploadTicket(
            UUID id,
            UUID groupId,
            UUID userId,
            String stagingKey,
            String contentType,
            long size,
            int durationMs,
            Instant expiresAt
    ) {
    }

    private StudyGroup requireMembership(
            UUID groupId,
            UUID userId
    ) {

        StudyGroup group = groups.findById(groupId)
                .orElseThrow(
                        () -> new NotFoundException(
                                "Study group not found"
                        )
                );

        if (!members.existsByGroup_IdAndUser_Id(
                groupId,
                userId
        )) {

            throw new ForbiddenException(
                    "Study group membership is required"
            );
        }

        return group;
    }

    private String normalizeContentType(String value) {

        if (value == null) {
            return "";
        }

        return value.split(";", 2)[0]
                .trim()
                .toLowerCase(Locale.ROOT);
    }

    private synchronized void ensureBucket()
            throws Exception {

        if (!storage.bucketExists(
                BucketExistsArgs.builder()
                        .bucket(bucket)
                        .build()
        )) {

            storage.makeBucket(
                    MakeBucketArgs.builder()
                            .bucket(bucket)
                            .build()
            );
        }
    }

    private String signedUrl(
            String objectKey,
            Method method
    ) throws Exception {

        return signer.getPresignedObjectUrl(
                GetPresignedObjectUrlArgs.builder()
                        .method(method)
                        .bucket(bucket)
                        .object(objectKey)
                        .region("us-east-1")
                        .expiry(URL_TTL_SECONDS)
                        .build()
        );
    }

    private ResponseStatusException unavailable() {

        return new ResponseStatusException(
                HttpStatus.SERVICE_UNAVAILABLE,
                "Media storage is unavailable"
        );
    }

    @Transactional(readOnly = true)
    public synchronized UploadGrant issueUpload(
            UUID groupId,
            UUID userId,
            UploadRequest request
    ) {

        requireMembership(groupId, userId);

        String contentType = normalizeContentType(
                request.contentType()
        );

        if (!AUDIO_TYPES.containsKey(contentType)) {

            throw new IllegalArgumentException(
                    "Unsupported audio content type"
            );
        }

        if (request.size() <= 0
                || request.size() > MAX_AUDIO_SIZE) {

            throw new IllegalArgumentException(
                    "Audio size must be between 1 byte and 10 MB"
            );
        }

        if (request.durationMs() <= 0
                || request.durationMs() > MAX_DURATION_MS) {

            throw new IllegalArgumentException(
                    "Invalid audio duration"
            );
        }

        Instant now = Instant.now();

        pending.entrySet().removeIf(
                entry -> !entry.getValue()
                        .expiresAt()
                        .isAfter(now)
        );

        if (pending.size() >= MAX_PENDING_UPLOADS) {

            throw new ResponseStatusException(
                    HttpStatus.SERVICE_UNAVAILABLE,
                    "Too many pending uploads"
            );
        }

        UUID uploadId = UUID.randomUUID();

        String stagingKey =
                "valet-staging/"
                        + groupId
                        + "/"
                        + userId
                        + "/"
                        + uploadId
                        + AUDIO_TYPES.get(contentType);

        try {

            ensureBucket();

            String url = signedUrl(
                    stagingKey,
                    Method.PUT
            );

            UploadTicket ticket = new UploadTicket(
                    uploadId,
                    groupId,
                    userId,
                    stagingKey,
                    contentType,
                    request.size(),
                    request.durationMs(),
                    Instant.now().plusSeconds(
                            URL_TTL_SECONDS
                    )
            );

            pending.put(uploadId, ticket);

            return new UploadGrant(
                    uploadId,
                    url,
                    "PUT",
                    contentType,
                    URL_TTL_SECONDS
            );

        } catch (Exception exception) {

            log.warn("Valet Key upload grant failed");

            throw unavailable();
        }
    }

    private StatObjectResponse stat(
            String objectKey
    ) throws Exception {

        return storage.statObject(
                StatObjectArgs.builder()
                        .bucket(bucket)
                        .object(objectKey)
                        .build()
        );
    }

    private void verifyObject(
            StatObjectResponse object,
            UploadTicket ticket
    ) {

        if (object.size() != ticket.size()
                || object.size() <= 0
                || object.size() > MAX_AUDIO_SIZE) {

            throw new IllegalArgumentException(
                    "Uploaded object size does not match grant"
            );
        }

        if (!ticket.contentType().equals(
                normalizeContentType(
                        object.contentType()
                )
        )) {

            throw new IllegalArgumentException(
                    "Uploaded content type does not match grant"
            );
        }
    }

    private void removeQuietly(String objectKey) {

        try {

            storage.removeObject(
                    RemoveObjectArgs.builder()
                            .bucket(bucket)
                            .object(objectKey)
                            .build()
            );

        } catch (Exception exception) {

            log.warn("Valet Key object cleanup failed");
        }
    }

    private void registerCleanup(
            String stagingKey,
            String finalKey
    ) {

        TransactionSynchronizationManager
                .registerSynchronization(

                        new TransactionSynchronization() {

                            @Override
                            public void afterCompletion(
                                    int status
                            ) {

                                removeQuietly(stagingKey);

                                if (status != STATUS_COMMITTED) {

                                    removeQuietly(finalKey);
                                }
                            }
                        }
                );
    }

    @Transactional
    public ChatMessageResponse completeUpload(
            UUID groupId,
            UUID userId,
            UUID uploadId
    ) {

        StudyGroup group = requireMembership(
                groupId,
                userId
        );

        User sender = users.findById(userId)
                .orElseThrow(
                        () -> new NotFoundException(
                                "User not found"
                        )
                );

        UploadTicket ticket = pending.get(uploadId);

        if (ticket == null) {

            throw new NotFoundException(
                    "Upload grant not found"
            );
        }

        if (!ticket.userId().equals(userId)
                || !ticket.groupId().equals(groupId)) {

            throw new ForbiddenException(
                    "Upload grant belongs to another user or group"
            );
        }

        if (!ticket.expiresAt().isAfter(Instant.now())) {

            pending.remove(uploadId, ticket);

            throw new ResponseStatusException(
                    HttpStatus.GONE,
                    "Upload grant has expired"
            );
        }

        /*
         * Atomically consume the grant.
         * Concurrent completion attempts cannot create
         * duplicate chat messages.
         */
        if (!pending.remove(uploadId, ticket)) {

            throw new ResponseStatusException(
                    HttpStatus.CONFLICT,
                    "Upload grant already consumed"
            );
        }

        String finalKey =
                "audio/"
                        + userId
                        + "/"
                        + UUID.randomUUID()
                        + AUDIO_TYPES.get(
                        ticket.contentType()
                );

        registerCleanup(
                ticket.stagingKey(),
                finalKey
        );

        try {

            StatObjectResponse uploaded = stat(
                    ticket.stagingKey()
            );

            verifyObject(uploaded, ticket);

            /*
             * Server-side conditional copy.
             * The ETag precondition prevents copying a
             * staging object replaced after verification.
             *
             * The final object has a different key and
             * has never been exposed through a PUT grant.
             */
            storage.copyObject(
                    CopyObjectArgs.builder()
                            .bucket(bucket)
                            .object(finalKey)
                            .source(
                                    CopySource.builder()
                                            .bucket(bucket)
                                            .object(
                                                    ticket.stagingKey()
                                            )
                                            .matchETag(
                                                    uploaded.etag()
                                            )
                                            .build()
                            )
                            .build()
            );

            verifyObject(
                    stat(finalKey),
                    ticket
            );

        } catch (IllegalArgumentException exception) {

            throw exception;

        } catch (ErrorResponseException exception) {

            String code =
                    exception.errorResponse().code();

            if ("NoSuchKey".equals(code)
                    || "NoSuchObject".equals(code)
                    || "NotFound".equals(code)) {

                throw new ResponseStatusException(
                        HttpStatus.CONFLICT,
                        "Audio must be uploaded before completion"
                );
            }

            if ("PreconditionFailed".equals(code)) {

                throw new ResponseStatusException(
                        HttpStatus.CONFLICT,
                        "Uploaded object changed during verification"
                );
            }

            throw unavailable();

        } catch (Exception exception) {

            throw unavailable();
        }

        ChatMessage message = messages.save(
                new ChatMessage(
                        group,
                        sender,
                        ChatMessageType.AUDIO,
                        null,
                        finalKey,
                        ticket.durationMs()
                )
        );

        return toResponse(message);
    }

    @Transactional(readOnly = true)
    public DownloadGrant issueDownload(
            UUID groupId,
            UUID userId,
            UUID messageId
    ) {

        requireMembership(groupId, userId);

        ChatMessage message = messages.findById(messageId)
                .orElseThrow(
                        () -> new NotFoundException(
                                "Chat message not found"
                        )
                );

        if (!message.getGroup().getId().equals(groupId)) {

            throw new NotFoundException(
                    "Message not found in this study group"
            );
        }

        if (message.getType() != ChatMessageType.AUDIO
                || message.getMediaUrl() == null
                || message.getMediaUrl().isBlank()) {

            throw new NotFoundException(
                    "Audio message not found"
            );
        }

        try {

            return new DownloadGrant(
                    signedUrl(
                            message.getMediaUrl(),
                            Method.GET
                    ),
                    "GET",
                    URL_TTL_SECONDS
            );

        } catch (Exception exception) {

            throw unavailable();
        }
    }

    private ChatMessageResponse toResponse(
            ChatMessage message
    ) {

        User sender = message.getSender();

        String avatarUrl = null;

        if (sender.getAvatarUrl() != null
                && !sender.getAvatarUrl().isBlank()) {

            avatarUrl =
                    "/api/users/"
                            + sender.getId()
                            + "/avatar";
        }

        ChatSenderResponse senderResponse =
                new ChatSenderResponse(
                        sender.getId(),
                        sender.getUsername(),
                        sender.getDisplayName(),
                        avatarUrl
                );

        UUID groupId =
                message.getGroup().getId();

        String mediaUrl =
                "/api/groups/"
                        + groupId
                        + "/messages/"
                        + message.getId()
                        + "/audio";

        return new ChatMessageResponse(
                message.getId(),
                groupId,
                senderResponse,
                message.getType(),
                message.getContent(),
                mediaUrl,
                message.getDurationMs(),
                message.getCreatedAt()
        );
    }
}
