import { apiClient } from "@/api/client"

import type {
    ChatHistoryPage,
    ChatMessage,
} from "@/types/chat"

interface UploadGrant {
    uploadId: string
    url: string
    method: "PUT"
    contentType: string
    expiresInSeconds: number
}

interface DownloadGrant {
    url: string
    method: "GET"
    expiresInSeconds: number
}

const MAX_AUDIO_SIZE =
    10 * 1024 * 1024

const MAX_DURATION_MS =
    5 * 60 * 1000

const SUPPORTED_AUDIO_TYPES =
    new Set([
        "audio/webm",
        "audio/ogg",
        "audio/mpeg",
        "audio/mp4",
    ])

/**
 * Storage requests must not use apiClient.
 *
 * apiClient automatically attaches the JWT.
 * MinIO receives only the scoped signed URL,
 * never the application's bearer token.
 */
async function storageRequest(
    url: string,
    options: RequestInit,
): Promise<Response> {

    const response = await fetch(
        url,
        {
            ...options,

            credentials: "omit",

            referrerPolicy: "no-referrer",

            redirect: "error",

            cache: "no-store",

            signal: AbortSignal.timeout(
                60_000,
            ),
        },
    )

    if (!response.ok) {

        throw new Error(
            `Media transfer failed (${response.status})`,
        )
    }

    return response
}

function validateAudio(
    audio: Blob,
    durationMs: number,
): string {

    const contentType =
        (audio.type || "audio/webm")
            .split(";")[0]
            .trim()
            .toLowerCase()

    if (
        !SUPPORTED_AUDIO_TYPES.has(
            contentType,
        )
    ) {

        throw new Error(
            "Unsupported audio format.",
        )
    }

    if (
        audio.size <= 0
        || audio.size > MAX_AUDIO_SIZE
    ) {

        throw new Error(
            "Voice message must not exceed 10 MB.",
        )
    }

    if (
        !Number.isFinite(durationMs)
        || durationMs <= 0
        || durationMs > MAX_DURATION_MS
    ) {

        throw new Error(
            "Voice message must not exceed 5 minutes.",
        )
    }

    return contentType
}

export const chatApi = {

    async getMessageHistory(
        groupId: string,
        page = 0,
        size = 30,
    ): Promise<ChatHistoryPage> {

        const response =
            await apiClient.get<ChatHistoryPage>(
                `/groups/${groupId}/messages`,
                {
                    params: {
                        page,
                        size,
                        sort: "createdAt,desc",
                    },
                },
            )

        return response.data
    },

    /**
     * GSS-33: Valet Key upload.
     *
     * 1. Request a scoped upload grant.
     * 2. Transfer audio directly to MinIO.
     * 3. Verify and commit the chat message.
     */
    async uploadAudio(
        groupId: string,
        audio: Blob,
        durationMs: number,
    ): Promise<ChatMessage> {

        const contentType =
            validateAudio(
                audio,
                durationMs,
            )

        const uploadPath =
            `/groups/${groupId}/messages/audio/uploads`

        const grantResponse =
            await apiClient.post<UploadGrant>(
                uploadPath,
                {
                    contentType,

                    size: audio.size,

                    durationMs:
                        Math.round(durationMs),
                },
            )

        const grant =
            grantResponse.data

        if (
            grant.method !== "PUT"
            || !grant.url
            || !grant.uploadId
            || grant.contentType !== contentType
        ) {

            throw new Error(
                "Invalid media upload grant.",
            )
        }

        await storageRequest(
            grant.url,
            {
                method: "PUT",

                headers: {
                    "Content-Type":
                    grant.contentType,
                },

                body: audio,
            },
        )

        const response =
            await apiClient.post<ChatMessage>(
                `${uploadPath}/${grant.uploadId}/complete`,
            )

        return response.data
    },

    /**
     * GSS-33: Valet Key download.
     *
     * Existing mediaUrl remains the stable API
     * resource identifier stored in chat messages.
     * Temporary signed URLs are never persisted.
     */
    async getAudioBlob(
        mediaUrl: string,
    ): Promise<Blob> {

        const path =
            mediaUrl.startsWith("/api/")
                ? mediaUrl.substring(4)
                : mediaUrl

        const validAudioPath =
            /^\/groups\/[^/]+\/messages\/[^/]+\/audio$/

        if (!validAudioPath.test(path)) {

            throw new Error(
                "Invalid voice message URL.",
            )
        }

        const grantResponse =
            await apiClient.get<DownloadGrant>(
                `${path}/download-url`,
            )

        const grant =
            grantResponse.data

        if (
            grant.method !== "GET"
            || !grant.url
        ) {

            throw new Error(
                "Invalid media download grant.",
            )
        }

        const response =
            await storageRequest(
                grant.url,
                {
                    method: "GET",
                },
            )

        return await response.blob()
    },
}
