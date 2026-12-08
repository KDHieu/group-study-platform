import {
    useEffect,
    useRef,
    useState,
} from "react"

import type { Client } from "@stomp/stompjs"

import {
    Loader2,
    MessageCircle,
    Send,
} from "lucide-react"

import { chatApi } from "@/api/chatApi"
import { createChatClient } from "@/api/chatSocket"

import VoiceMessagePlayer from "@/components/chat/VoiceMessagePlayer"
import VoiceRecorder from "@/components/chat/VoiceRecorder"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

import {
    Avatar,
    AvatarFallback,
    AvatarImage,
} from "@/components/ui/avatar"

import type {
    ChatMessage,
    TypingEvent,
} from "@/types/chat"

interface GroupChatProps {
    groupId: string
    currentUserId: string
}

function resolveAvatarUrl(
    avatarUrl: string | null,
): string | null {
    if (!avatarUrl) {
        return null
    }

    if (
        avatarUrl.startsWith("http://")
        || avatarUrl.startsWith("https://")
    ) {
        return avatarUrl
    }

    const apiBaseUrl =
        import.meta.env.VITE_API_BASE_URL
        ?? "http://localhost:8080/api"

    const apiOrigin =
        apiBaseUrl.replace(/\/api\/?$/, "")

    return `${apiOrigin}${
        avatarUrl.startsWith("/") ? "" : "/"
    }${avatarUrl}`
}

function getInitials(displayName: string): string {
    const parts =
        displayName.trim().split(/\s+/).filter(Boolean)

    if (parts.length === 0) {
        return "?"
    }

    if (parts.length === 1) {
        return parts[0].charAt(0).toUpperCase()
    }

    return (
        parts[0].charAt(0)
        + parts[parts.length - 1].charAt(0)
    ).toUpperCase()
}

function formatMessageTime(createdAt: string): string {
    return new Date(createdAt).toLocaleTimeString(
        [],
        {
            hour: "2-digit",
            minute: "2-digit",
        },
    )
}

function formatMessageDate(createdAt: string): string {
    return new Date(createdAt).toLocaleDateString(
        [],
        {
            weekday: "short",
            day: "numeric",
            month: "short",
            year: "numeric",
        },
    )
}

const avatarColors = [
    "bg-primary/12 text-primary",
    "bg-info/12 text-info",
    "bg-success/12 text-success",
    "bg-streak/12 text-streak",
    "bg-violet-500/12 text-violet-700 dark:text-violet-300",
]

function avatarColor(id: string): string {
    let hash = 0

    for (let index = 0; index < id.length; index++) {
        hash = (
            Math.imul(31, hash)
            + id.charCodeAt(index)
        ) >>> 0
    }

    return avatarColors[hash % avatarColors.length]
}

export default function GroupChat({
                                      groupId,
                                      currentUserId,
                                  }: GroupChatProps) {
    const clientRef =
        useRef<Client | null>(null)

    const typingTimeoutRef =
        useRef<number | null>(null)

    const bottomRef =
        useRef<HTMLDivElement | null>(null)

    const [messages, setMessages] =
        useState<ChatMessage[]>([])

    const [message, setMessage] =
        useState("")

    const [typingUsers, setTypingUsers] =
        useState<Record<string, TypingEvent>>({})

    const [connected, setConnected] =
        useState(false)

    const [loading, setLoading] =
        useState(true)

    const [loadingOlder, setLoadingOlder] =
        useState(false)

    const [page, setPage] =
        useState(0)

    const [hasMore, setHasMore] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    function scrollToBottom(
        behavior: ScrollBehavior = "smooth",
    ) {
        const reducedMotion =
            window.matchMedia(
                "(prefers-reduced-motion: reduce)",
            ).matches

        bottomRef.current?.scrollIntoView({
            behavior: reducedMotion ? "auto" : behavior,
        })
    }

    function appendMessage(incoming: ChatMessage) {
        setMessages(current => {
            if (current.some(item => item.id === incoming.id)) {
                return current
            }

            return [...current, incoming]
        })
    }

    function updateTypingUser(event: TypingEvent) {
        setTypingUsers(current => {
            const next = { ...current }

            if (event.typing) {
                next[event.userId] = event
            } else {
                delete next[event.userId]
            }

            return next
        })
    }

    function publishTyping(typing: boolean) {
        const client = clientRef.current

        if (!client?.connected) {
            return
        }

        client.publish({
            destination: `/app/groups/${groupId}/typing`,
            body: JSON.stringify({ typing }),
        })
    }

    function handleMessageChange(value: string) {
        setMessage(value)

        if (!connected) {
            return
        }

        publishTyping(value.trim().length > 0)

        if (typingTimeoutRef.current !== null) {
            window.clearTimeout(typingTimeoutRef.current)
        }

        if (!value.trim()) {
            typingTimeoutRef.current = null
            return
        }

        typingTimeoutRef.current =
            window.setTimeout(() => {
                publishTyping(false)
                typingTimeoutRef.current = null
            }, 1200)
    }

    function sendMessage() {
        const client = clientRef.current
        const content = message.trim()

        if (!client?.connected || !content) {
            return
        }

        client.publish({
            destination: `/app/groups/${groupId}/messages`,
            body: JSON.stringify({ content }),
        })

        publishTyping(false)

        if (typingTimeoutRef.current !== null) {
            window.clearTimeout(typingTimeoutRef.current)
            typingTimeoutRef.current = null
        }

        setMessage("")
    }

    async function loadOlderMessages() {
        if (loadingOlder || !hasMore) {
            return
        }

        const nextPage = page + 1

        try {
            setLoadingOlder(true)

            const response =
                await chatApi.getMessageHistory(
                    groupId,
                    nextPage,
                    30,
                )

            const olderMessages =
                [...response.content].reverse()

            setMessages(current => {
                const existingIds =
                    new Set(current.map(item => item.id))

                const uniqueOlder =
                    olderMessages.filter(
                        item => !existingIds.has(item.id),
                    )

                return [...uniqueOlder, ...current]
            })

            setPage(response.page.number)

            setHasMore(
                response.page.number + 1
                < response.page.totalPages,
            )

        } catch {
            setError("Could not load older messages.")

        } finally {
            setLoadingOlder(false)
        }
    }

    async function sendVoiceMessage(
        audio: Blob,
        durationMs: number,
    ) {
        await chatApi.uploadAudio(
            groupId,
            audio,
            durationMs,
        )
    }

    useEffect(() => {
        let cancelled = false

        async function loadInitialMessages() {
            try {
                setLoading(true)
                setError(null)
                setMessages([])
                setPage(0)
                setHasMore(false)

                const response =
                    await chatApi.getMessageHistory(
                        groupId,
                        0,
                        30,
                    )

                if (cancelled) {
                    return
                }

                setMessages(
                    [...response.content].reverse(),
                )

                setPage(response.page.number)

                setHasMore(
                    response.page.number + 1
                    < response.page.totalPages,
                )

            } catch {
                if (!cancelled) {
                    setError("Could not load chat history.")
                }

            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadInitialMessages()

        return () => {
            cancelled = true
        }
    }, [groupId])

    useEffect(() => {
        const client = createChatClient(
            () => {
                setConnected(true)
                setError(null)

                client.subscribe(
                    `/topic/groups/${groupId}/messages`,
                    frame => {
                        try {
                            const incoming =
                                JSON.parse(frame.body) as ChatMessage

                            appendMessage(incoming)

                            window.setTimeout(
                                () => scrollToBottom(),
                                0,
                            )
                        } catch {
                            setError(
                                "Received an invalid chat message.",
                            )
                        }
                    },
                )

                client.subscribe(
                    `/topic/groups/${groupId}/typing`,
                    frame => {
                        try {
                            const event =
                                JSON.parse(frame.body) as TypingEvent

                            updateTypingUser(event)
                        } catch {
                            setError(
                                "Received an invalid typing event.",
                            )
                        }
                    },
                )
            },

            socketError => {
                setError(socketError)
            },

            () => {
                setConnected(false)
                setTypingUsers({})
            },
        )

        clientRef.current = client
        client.activate()

        return () => {
            if (typingTimeoutRef.current !== null) {
                window.clearTimeout(typingTimeoutRef.current)
                typingTimeoutRef.current = null
            }

            if (client.connected) {
                client.publish({
                    destination: `/app/groups/${groupId}/typing`,
                    body: JSON.stringify({
                        typing: false,
                    }),
                })
            }

            void client.deactivate()
            clientRef.current = null
        }
    }, [groupId])

    useEffect(() => {
        if (!loading) {
            scrollToBottom("auto")
        }
    }, [loading])

    const visibleTypingUsers =
        Object.values(typingUsers).filter(
            typingUser =>
                typingUser.userId !== currentUserId,
        )

    const typingMessage =
        visibleTypingUsers.length > 0
            ? `${visibleTypingUsers
                .map(user => user.displayName)
                .join(", ")} ${
                visibleTypingUsers.length === 1
                    ? "is"
                    : "are"
            } typing...`
            : ""

    return (
        <div className="flex h-full min-h-0 min-w-0 flex-col bg-background">

            {/* Conversation feed */}

            <div className="min-h-0 flex-1 overflow-y-auto px-2 py-4 sm:px-5">

                {hasMore && (
                    <div className="mb-4 flex justify-center">
                        <Button
                            size="sm"
                            variant="outline"
                            disabled={loadingOlder}
                            onClick={() => void loadOlderMessages()}
                        >
                            {loadingOlder ? (
                                <>
                                    <Loader2 className="animate-spin motion-reduce:animate-none" />
                                    Loading...
                                </>
                            ) : (
                                "Load older messages"
                            )}
                        </Button>
                    </div>
                )}

                {loading ? (
                    <div className="flex h-full items-center justify-center gap-2 text-sm text-muted-foreground">
                        <Loader2 className="size-4 animate-spin motion-reduce:animate-none" />
                        Loading messages...
                    </div>
                ) : messages.length === 0 ? (
                    <div className="flex h-full items-center justify-center px-5">
                        <div className="max-w-sm text-center">
                            <div className="icon-tile icon-tile-primary mx-auto mb-4 size-14 rounded-xl">
                                <MessageCircle className="size-6" />
                            </div>

                            <p className="font-semibold">
                                {error
                                    ? "Unable to load conversation"
                                    : "Start a conversation"}
                            </p>

                            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                                {error
                                    ? "Please check your connection."
                                    : "Send a message to your study group to get started."}
                            </p>
                        </div>
                    </div>
                ) : (
                    <div className="space-y-1">
                        {messages.map((chatMessage, index) => {
                            const sender = chatMessage.sender

                            const ownMessage =
                                sender.id === currentUserId

                            const avatarUrl =
                                resolveAvatarUrl(sender.avatarUrl)

                            const dateLabel =
                                formatMessageDate(chatMessage.createdAt)

                            const showDate =
                                index === 0
                                || dateLabel !== formatMessageDate(
                                    messages[index - 1].createdAt,
                                )

                            return (
                                <div key={chatMessage.id}>

                                    {showDate && (
                                        <div className="flex items-center gap-3 px-2 pb-3 pt-4">
                                            <div className="h-px flex-1 bg-border" />

                                            <span className="shrink-0 text-[11px] font-medium text-muted-foreground">
                                                {dateLabel}
                                            </span>

                                            <div className="h-px flex-1 bg-border" />
                                        </div>
                                    )}

                                    <article
                                        className={`
                                            flex min-w-0
                                            items-start gap-3
                                            rounded-lg px-2.5 py-3
                                            transition-colors duration-150
                                            ${ownMessage
                                            ? "bg-primary/5 hover:bg-primary/8"
                                            : "hover:bg-muted/60"}
                                        `}
                                    >
                                        <Avatar className="mt-0.5 size-9 shrink-0 sm:size-10">
                                            {avatarUrl && (
                                                <AvatarImage
                                                    src={avatarUrl}
                                                    alt={sender.displayName}
                                                />
                                            )}

                                            <AvatarFallback
                                                className={`text-xs font-semibold ${avatarColor(sender.id)}`}
                                            >
                                                {getInitials(sender.displayName)}
                                            </AvatarFallback>
                                        </Avatar>

                                        <div className="min-w-0 flex-1">
                                            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                                                <span
                                                    className={`break-all text-sm font-semibold ${
                                                        ownMessage
                                                            ? "text-primary"
                                                            : "text-foreground"
                                                    }`}
                                                >
                                                    {sender.displayName}
                                                </span>

                                                {ownMessage && (
                                                    <span className="text-[10px] font-medium text-muted-foreground">
                                                        You
                                                    </span>
                                                )}

                                                <time
                                                    dateTime={chatMessage.createdAt}
                                                    className="text-[11px] text-muted-foreground"
                                                >
                                                    {formatMessageTime(
                                                        chatMessage.createdAt,
                                                    )}
                                                </time>
                                            </div>

                                            <div className="mt-1 min-w-0">
                                                {chatMessage.type === "TEXT" ? (
                                                    <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground">
                                                        {chatMessage.content}
                                                    </p>
                                                ) : (
                                                    chatMessage.type === "AUDIO"
                                                    && chatMessage.mediaUrl
                                                ) ? (
                                                    <div className="mt-2 w-fit max-w-full overflow-x-auto rounded-xl border bg-card p-3">
                                                        <VoiceMessagePlayer
                                                            mediaUrl={chatMessage.mediaUrl}
                                                            durationMs={chatMessage.durationMs}
                                                        />
                                                    </div>
                                                ) : (
                                                    <p className="text-sm text-muted-foreground">
                                                        [{chatMessage.type}]
                                                    </p>
                                                )}
                                            </div>
                                        </div>
                                    </article>
                                </div>
                            )
                        })}

                        <div ref={bottomRef} />
                    </div>
                )}
            </div>

            {/* Message composer */}

            <div className="shrink-0 bg-background px-3 pb-4 pt-2 sm:px-5">

                {error && (
                    <div
                        role="alert"
                        className="mb-2 rounded-lg border border-destructive/20 bg-destructive/5 px-3 py-2 text-xs text-destructive"
                    >
                        {error}
                    </div>
                )}

                <div className="mb-2 flex min-h-5 items-center justify-between gap-3 px-1">
                    <div className="min-w-0 flex-1">
                        {typingMessage && (
                            <p
                                aria-live="polite"
                                className="truncate text-xs text-muted-foreground"
                            >
                                {typingMessage}
                            </p>
                        )}
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5 text-[11px] text-muted-foreground">
                        <span
                            className={`size-1.5 rounded-full ${
                                connected
                                    ? "bg-success"
                                    : "bg-warning"
                            }`}
                        />

                        {connected
                            ? "Connected"
                            : "Connecting..."}
                    </div>
                </div>

                <div className="
                    flex min-w-0 items-center
                    gap-2 rounded-xl border
                    bg-card p-2
                    transition-colors
                    focus-within:border-ring/60
                ">
                    <Input
                        placeholder={
                            connected
                                ? "Write a message..."
                                : "Connecting to room..."
                        }
                        aria-label="Write a message"
                        value={message}
                        disabled={!connected}
                        maxLength={2000}
                        className="
                            h-10 min-w-0 flex-1
                            border-transparent
                            bg-transparent px-3
                            shadow-none
                            focus-visible:border-transparent
                            focus-visible:ring-0
                            dark:bg-transparent
                        "
                        onChange={event =>
                            handleMessageChange(event.target.value)
                        }
                        onKeyDown={event => {
                            if (
                                event.key === "Enter"
                                && !event.shiftKey
                                && !event.nativeEvent.isComposing
                            ) {
                                event.preventDefault()
                                sendMessage()
                            }
                        }}
                    />

                    <VoiceRecorder
                        disabled={!connected}
                        onSend={sendVoiceMessage}
                    />

                    <Button
                        size="icon"
                        className="size-9 shrink-0"
                        disabled={
                            !connected || !message.trim()
                        }
                        title="Send message"
                        aria-label="Send message"
                        onClick={sendMessage}
                    >
                        <Send className="size-4" />
                    </Button>
                </div>

                <div className="mt-2 hidden items-center justify-between px-1 text-[10px] text-muted-foreground sm:flex">
                    <span>
                        Enter to send
                    </span>

                    <span className="tabular-nums">
                        {message.length}/2000
                    </span>
                </div>
            </div>
        </div>
    )
}
