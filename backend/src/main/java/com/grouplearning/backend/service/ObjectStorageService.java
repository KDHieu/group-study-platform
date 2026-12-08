package com.grouplearning.backend.service;

import com.grouplearning.backend.resilience
        .DependencyCircuitBreakers;

import io.minio.BucketExistsArgs;
import io.minio.GetObjectArgs;
import io.minio.MakeBucketArgs;
import io.minio.MinioClient;
import io.minio.PutObjectArgs;
import io.minio.RemoveObjectArgs;
import io.minio.StatObjectArgs;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import org.springframework.web.multipart.MultipartFile;

import java.util.Set;
import java.util.UUID;

@Service
public class ObjectStorageService {

    private final MinioClient minioClient;

    private final String bucket;

    private final DependencyCircuitBreakers circuitBreakers;

    private static final long MAX_AVATAR_SIZE =
            5 * 1024 * 1024;

    private static final long MAX_AUDIO_SIZE =
            10 * 1024 * 1024;

    private static final Set<String>
            ALLOWED_CONTENT_TYPES = Set.of(
            "image/jpeg",
            "image/png",
            "image/webp"
    );

    @Autowired
    public ObjectStorageService(
            MinioClient minioClient,

            @Value("${app.storage.bucket}")
            String bucket,

            DependencyCircuitBreakers circuitBreakers
    ) {

        this.minioClient = minioClient;

        this.bucket = bucket;

        this.circuitBreakers = circuitBreakers;
    }

    /*
     * Compatibility constructor for existing unit tests.
     */
    public ObjectStorageService(
            MinioClient minioClient,
            String bucket
    ) {

        this(
                minioClient,
                bucket,
                new DependencyCircuitBreakers(false)
        );
    }

    public record StoredObject(
            byte[] content,
            String contentType
    ) {
    }

    public String uploadAvatar(
            UUID userId,
            MultipartFile file
    ) {

        /*
         * Validation must execute before the circuit
         * breaker. Invalid user input is not a
         * dependency availability failure.
         */
        validateAvatar(file);

        String extension =
                getExtension(
                        file.getOriginalFilename()
                );

        String objectName =
                "avatars/"
                        + userId
                        + "/"
                        + UUID.randomUUID()
                        + extension;

        /*
         * GSS-31: Protect the complete storage operation.
         */
        return circuitBreakers.minio(() -> {

            ensureBucketExists();

            minioClient.putObject(
                    PutObjectArgs.builder()

                            .bucket(bucket)

                            .object(objectName)

                            .stream(
                                    file.getInputStream(),
                                    file.getSize(),
                                    -1
                            )

                            .contentType(
                                    file.getContentType()
                            )

                            .build()
            );

            return objectName;
        });
    }

    private synchronized void ensureBucketExists()
            throws Exception {

        boolean exists =
                minioClient.bucketExists(
                        BucketExistsArgs.builder()

                                .bucket(bucket)

                                .build()
                );

        if (!exists) {

            minioClient.makeBucket(
                    MakeBucketArgs.builder()

                            .bucket(bucket)

                            .build()
            );
        }
    }

    private String getExtension(
            String filename
    ) {

        if (filename == null) {

            return "";
        }

        int dotIndex =
                filename.lastIndexOf('.');

        if (dotIndex < 0) {

            return "";
        }

        return filename.substring(dotIndex);
    }

    private void validateAvatar(
            MultipartFile file
    ) {

        if (file == null || file.isEmpty()) {

            throw new IllegalArgumentException(
                    "Avatar file must not be empty"
            );
        }

        if (file.getSize() > MAX_AVATAR_SIZE) {

            throw new IllegalArgumentException(
                    "Avatar file size must not exceed 5 MB"
            );
        }

        String contentType =
                file.getContentType();

        if (contentType == null
                || !ALLOWED_CONTENT_TYPES.contains(contentType)) {

            throw new IllegalArgumentException(
                    "Avatar must be JPEG, PNG, or WebP"
            );
        }
    }

    public StoredObject getObject(
            String objectName
    ) {

        /*
         * GSS-31: Both metadata retrieval and content
         * download are part of one protected operation.
         */
        return circuitBreakers.minio(() -> {

            var metadata =
                    minioClient.statObject(
                            StatObjectArgs.builder()

                                    .bucket(bucket)

                                    .object(objectName)

                                    .build()
                    );

            try (
                    var stream =
                            minioClient.getObject(
                                    GetObjectArgs.builder()

                                            .bucket(bucket)

                                            .object(objectName)

                                            .build()
                            )
            ) {

                return new StoredObject(
                        stream.readAllBytes(),

                        metadata.contentType()
                );
            }
        });
    }

    public String uploadAudio(
            UUID userId,
            MultipartFile file
    ) {

        validateAudio(file);

        String extension =
                resolveAudioExtension(
                        file.getContentType()
                );

        String objectKey =
                "audio/"
                        + userId
                        + "/"
                        + UUID.randomUUID()
                        + extension;

        /*
         * GSS-31: No application-level automatic retry
         * for operations with storage side effects.
         */
        return circuitBreakers.minio(() -> {

            ensureBucketExists();

            minioClient.putObject(
                    PutObjectArgs.builder()

                            .bucket(bucket)

                            .object(objectKey)

                            .stream(
                                    file.getInputStream(),
                                    file.getSize(),
                                    -1
                            )

                            .contentType(
                                    file.getContentType()
                            )

                            .build()
            );

            return objectKey;
        });
    }

    private void validateAudio(
            MultipartFile file
    ) {

        if (file == null || file.isEmpty()) {

            throw new IllegalArgumentException(
                    "Audio file must not be empty"
            );
        }

        if (file.getSize() > MAX_AUDIO_SIZE) {

            throw new IllegalArgumentException(
                    "Audio file size must not exceed 10 MB"
            );
        }

        String contentType =
                normalizeContentType(
                        file.getContentType()
                );

        if (contentType == null) {

            throw new IllegalArgumentException(
                    "Audio content type is required"
            );
        }

        boolean supported =
                contentType.equals("audio/webm")
                        || contentType.equals("audio/ogg")
                        || contentType.equals("audio/mpeg")
                        || contentType.equals("audio/mp4");

        if (!supported) {

            throw new IllegalArgumentException(
                    "Unsupported audio format"
            );
        }
    }

    private String resolveAudioExtension(
            String contentType
    ) {

        String normalized =
                normalizeContentType(
                        contentType
                );

        return switch (normalized) {

            case "audio/webm" -> ".webm";

            case "audio/ogg" -> ".ogg";

            case "audio/mpeg" -> ".mp3";

            case "audio/mp4" -> ".m4a";

            default ->
                    throw new IllegalArgumentException(
                            "Unsupported audio format"
                    );
        };
    }

    private String normalizeContentType(
            String contentType
    ) {

        if (contentType == null) {

            return null;
        }

        int separatorIndex =
                contentType.indexOf(';');

        if (separatorIndex >= 0) {

            return contentType
                    .substring(
                            0,
                            separatorIndex
                    )
                    .trim()
                    .toLowerCase();
        }

        return contentType
                .trim()
                .toLowerCase();
    }

    public void deleteObject(
            String objectName
    ) {

        if (objectName == null
                || objectName.isBlank()) {

            return;
        }

        /*
         * GSS-31: Best-effort deletion uses the same
         * MinIO failure domain.
         */
        circuitBreakers.minio(() -> {

            minioClient.removeObject(
                    RemoveObjectArgs.builder()

                            .bucket(bucket)

                            .object(objectName)

                            .build()
            );

            return null;
        });
    }
}
