import {
    ArrowLeft,
    Loader2,
    MessageCircle,
    Search,
    Send,
    UserRound,
} from "lucide-react"

import {
    useCallback,
    useEffect,
    useMemo,
    useRef,
    useState,
} from "react"

import type { FormEvent } from "react"

import {
    Link,
    useNavigate,
    useParams,
} from "react-router-dom"

import { directMessageApi } from "@/api/directMessageApi"
import { getApiErrorMessage } from "@/api/error"
import { createChatClient } from "@/api/chatSocket"
import { resolveAvatarUrl } from "@/api/profileApi"
import { useAuth } from "@/auth/useAuth"

import {
    Avatar,
    AvatarFallback,
    AvatarImage,
} from "@/components/ui/avatar"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"

import type {
    DirectConversation,
    DirectMessage,
} from "@/types/directMessage"

interface MessageState {
    userId: string | null
    items: DirectMessage[]
    page: number
    hasMore: boolean
}

function getDisplayName(
    conversation: DirectConversation,
): string {
    return (
        conversation.displayName?.trim()
        || conversation.username
    )
}

function getInitials(value: string): string {
    const parts =
        value.trim().split(/\s+/).filter(Boolean)

    if (parts.length === 0) {
        return "?"
    }

    if (parts.length === 1) {
        return parts[0].slice(0, 2).toUpperCase()
    }

    return (
        parts[0][0]
        + parts[parts.length - 1][0]
    ).toUpperCase()
}

function formatMessageTime(createdAt: string): string {
    return new Date(createdAt).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
    })
}

function formatMessageDate(createdAt: string): string {
    const date = new Date(createdAt)

    if (date.toDateString() === new Date().toDateString()) {
        return "Today"
    }

    return date.toLocaleDateString([], {
        weekday: "short",
        month: "short",
        day: "numeric",
        year: "numeric",
    })
}

function formatConversationTime(createdAt: string): string {
    const date = new Date(createdAt)

    if (date.toDateString() === new Date().toDateString()) {
        return formatMessageTime(createdAt)
    }

    return date.toLocaleDateString([], {
        month: "short",
        day: "numeric",
    })
}

const avatarColors = [
    "bg-primary/12 text-primary",
    "bg-info/12 text-info",
    "bg-success/12 text-success",
    "bg-streak/12 text-streak",
    "bg-violet-500/12 text-violet-700 dark:text-violet-300",
]

function getAvatarColor(id: string): string {
    let hash = 0

    for (let index = 0; index < id.length; index++) {
        hash = (
            Math.imul(31, hash)
            + id.charCodeAt(index)
        ) >>> 0
    }

    return avatarColors[hash % avatarColors.length]
}

function ConversationAvatar({
                                conversation,
                            }: {
    conversation: DirectConversation
}) {
    const name = getDisplayName(conversation)

    return (
        <Avatar className="size-10 shrink-0">
            <AvatarImage
                src={
                    resolveAvatarUrl(conversation.avatarUrl)
                    ?? undefined
                }
                alt={name}
            />

            <AvatarFallback
                className={`text-xs font-semibold ${getAvatarColor(conversation.userId)}`}
            >
                {getInitials(name)}
            </AvatarFallback>
        </Avatar>
    )
}

export default function MessagesPage() {
    const {
        userId: selectedUserId,
    } = useParams()

    const navigate = useNavigate()
    const { user } = useAuth()

    const currentUserId = user?.id ?? null

    const bottomRef =
        useRef<HTMLDivElement | null>(null)

    const [conversations, setConversations] =
        useState<DirectConversation[]>([])

    const [messageState, setMessageState] =
        useState<MessageState>({
            userId: null,
            items: [],
            page: 0,
            hasMore: false,
        })

    const [search, setSearch] =
        useState("")

    const [message, setMessage] =
        useState("")

    const [loadingConversations, setLoadingConversations] =
        useState(true)

    const [loadingOlder, setLoadingOlder] =
        useState(false)

    const [sending, setSending] =
        useState(false)

    const [connected, setConnected] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [conversationError, setConversationError] =
        useState<string | null>(null)

    const [retryKey, setRetryKey] =
        useState(0)

    const selectedConversation = useMemo(
        () =>
            conversations.find(
                conversation =>
                    conversation.userId === selectedUserId,
            ) ?? null,
        [conversations, selectedUserId],
    )

    const filteredConversations = useMemo(() => {
        const normalized =
            search.trim().toLowerCase()

        if (!normalized) {
            return conversations
        }

        return conversations.filter(conversation =>
            getDisplayName(conversation)
                .toLowerCase()
                .includes(normalized)
            || conversation.username
                .toLowerCase()
                .includes(normalized),
        )
    }, [conversations, search])

    const visibleMessages =
        messageState.userId === selectedUserId
            ? messageState.items
            : []

    const loadingMessages =
        Boolean(selectedUserId)
        && messageState.userId !== selectedUserId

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

    const applyIncomingMessage = useCallback(
        (incoming: DirectMessage) => {
            if (!currentUserId) {
                return
            }

            const otherUserId =
                incoming.senderId === currentUserId
                    ? incoming.receiverId
                    : incoming.senderId

            setMessageState(current => {
                if (current.userId !== otherUserId) {
                    return current
                }

                if (
                    current.items.some(
                        item => item.id === incoming.id,
                    )
                ) {
                    return current
                }

                return {
                    ...current,
                    items: [
                        ...current.items,
                        incoming,
                    ],
                }
            })

            setConversations(current => {
                const conversation =
                    current.find(
                        item => item.userId === otherUserId,
                    )

                if (!conversation) {
                    return current
                }

                return [
                    {
                        ...conversation,
                        lastMessage: incoming,
                    },
                    ...current.filter(
                        item => item.userId !== otherUserId,
                    ),
                ]
            })

            window.setTimeout(
                () => scrollToBottom(),
                0,
            )
        },
        [currentUserId],
    )

    useEffect(() => {
        let cancelled = false

        async function loadConversations() {
            try {
                setLoadingConversations(true)
                setConversationError(null)

                const response =
                    await directMessageApi.getConversations()

                if (!cancelled) {
                    setConversations(response)
                }

            } catch (requestError) {
                if (!cancelled) {
                    setConversations([])

                    setConversationError(
                        getApiErrorMessage(
                            requestError,
                            "Could not load conversations.",
                        ),
                    )
                }

            } finally {
                if (!cancelled) {
                    setLoadingConversations(false)
                }
            }
        }

        void loadConversations()

        return () => {
            cancelled = true
        }
    }, [retryKey])

    useEffect(() => {
        if (!selectedUserId) {
            return
        }

        const currentSelectedUserId = selectedUserId

        let cancelled = false

        async function loadConversation() {
            try {
                setError(null)

                const response =
                    await directMessageApi.getConversation(
                        currentSelectedUserId,
                        0,
                        30,
                    )

                if (cancelled) {
                    return
                }

                setMessageState({
                    userId: currentSelectedUserId,
                    items: [...response.content].reverse(),
                    page: response.page.number,
                    hasMore:
                        response.page.number + 1
                        < response.page.totalPages,
                })

                window.setTimeout(
                    () => scrollToBottom("auto"),
                    0,
                )

            } catch (requestError) {
                if (cancelled) {
                    return
                }

                setMessageState({
                    userId: currentSelectedUserId,
                    items: [],
                    page: 0,
                    hasMore: false,
                })

                setError(
                    getApiErrorMessage(
                        requestError,
                        "Could not load messages.",
                    ),
                )
            }
        }

        void loadConversation()

        return () => {
            cancelled = true
        }
    }, [selectedUserId])

    useEffect(() => {
        if (!currentUserId) {
            return
        }

        const client = createChatClient(
            () => {
                setConnected(true)

                client.subscribe(
                    "/user/queue/messages",
                    frame => {
                        try {
                            const incoming =
                                JSON.parse(frame.body) as DirectMessage

                            applyIncomingMessage(incoming)

                        } catch {
                            setError(
                                "Received an invalid direct message.",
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
            },
        )

        client.activate()

        return () => {
            void client.deactivate()
        }
    }, [currentUserId, applyIncomingMessage])

    async function loadOlderMessages() {
        if (
            !selectedUserId
            || messageState.userId !== selectedUserId
            || !messageState.hasMore
            || loadingOlder
        ) {
            return
        }

        const currentSelectedUserId = selectedUserId
        const nextPage = messageState.page + 1

        try {
            setLoadingOlder(true)

            const response =
                await directMessageApi.getConversation(
                    currentSelectedUserId,
                    nextPage,
                    30,
                )

            const olderMessages =
                [...response.content].reverse()

            setMessageState(current => {
                if (
                    current.userId !== currentSelectedUserId
                ) {
                    return current
                }

                const existingIds =
                    new Set(current.items.map(item => item.id))

                const uniqueOlder =
                    olderMessages.filter(
                        item => !existingIds.has(item.id),
                    )

                return {
                    userId: currentSelectedUserId,
                    items: [
                        ...uniqueOlder,
                        ...current.items,
                    ],
                    page: response.page.number,
                    hasMore:
                        response.page.number + 1
                        < response.page.totalPages,
                }
            })

        } catch (requestError) {
            setError(
                getApiErrorMessage(
                    requestError,
                    "Could not load older messages.",
                ),
            )

        } finally {
            setLoadingOlder(false)
        }
    }

    async function handleSubmit(
        event: FormEvent<HTMLFormElement>,
    ) {
        event.preventDefault()

        if (!selectedUserId || sending) {
            return
        }

        const content = message.trim()

        if (!content) {
            return
        }

        try {
            setSending(true)
            setError(null)

            const response =
                await directMessageApi.sendMessage(
                    selectedUserId,
                    { content },
                )

            setMessage("")
            applyIncomingMessage(response)

        } catch (requestError) {
            setError(
                getApiErrorMessage(
                    requestError,
                    "Could not send message.",
                ),
            )

        } finally {
            setSending(false)
        }
    }

    function openConversation(userId: string) {
        if (sending) {
            return
        }

        if (userId !== selectedUserId) {
            setMessage("")
        }

        navigate(`/messages/${userId}`)
    }

    function closeConversationOnMobile() {
        if (sending) {
            return
        }

        setMessage("")
        navigate("/messages")
    }

    return (
        <div className="flex h-full min-h-0 min-w-0 overflow-hidden bg-background">

            {/* Conversations sidebar */}

            <aside
                className={`
                    min-h-0 shrink-0 flex-col border-r bg-card
                    ${selectedConversation
                    ? "hidden md:flex md:w-60 lg:w-72 2xl:w-80"
                    : "flex w-full md:w-60 lg:w-72 2xl:w-80"}
                `}
            >
                <div className="space-y-4 border-b px-4 py-4">
                    <div className="flex items-center gap-2.5">
                        <div className="icon-tile icon-tile-primary size-9">
                            <MessageCircle className="size-4" />
                        </div>

                        <div className="min-w-0">
                            <h1 className="text-base font-semibold">
                                Messages
                            </h1>

                            <p className="text-xs text-muted-foreground">
                                Chat with your friends
                            </p>
                        </div>
                    </div>

                    <div className="relative">
                        <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />

                        <Input
                            value={search}
                            className="h-9 bg-background pl-9"
                            placeholder="Search friends..."
                            aria-label="Search conversations"
                            onChange={event =>
                                setSearch(event.target.value)
                            }
                        />
                    </div>
                </div>

                <div className="min-h-0 flex-1 overflow-y-auto p-2">
                    <div className="flex items-center justify-between px-2 py-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                            Conversations
                        </span>

                        {!loadingConversations && !conversationError && (
                            <span className="text-xs text-muted-foreground">
                                {filteredConversations.length}
                            </span>
                        )}
                    </div>

                    {loadingConversations ? (
                        <div className="space-y-2">
                            {[0, 1, 2, 3].map(index => (
                                <Skeleton
                                    key={index}
                                    className="h-14 w-full rounded-lg"
                                />
                            ))}
                        </div>
                    ) : conversationError ? (
                        <div className="space-y-3 p-3">
                            <p className="text-xs text-destructive">
                                {conversationError}
                            </p>

                            <Button
                                variant="outline"
                                size="sm"
                                onClick={() =>
                                    setRetryKey(value => value + 1)
                                }
                            >
                                Try again
                            </Button>
                        </div>
                    ) : filteredConversations.length === 0 ? (
                        <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
                            <div className="icon-tile icon-tile-primary size-12">
                                <UserRound className="size-5" />
                            </div>

                            <p className="text-sm font-medium">
                                {search
                                    ? "No matching friends"
                                    : "No conversations yet"}
                            </p>

                            <p className="text-xs text-muted-foreground">
                                {search
                                    ? "Try another search term."
                                    : "Add friends to start messaging."}
                            </p>

                            {!search && (
                                <Button
                                    variant="outline"
                                    size="sm"
                                    render={<Link to="/friends" />}
                                >
                                    Find friends
                                </Button>
                            )}
                        </div>
                    ) : (
                        <div className="space-y-1">
                            {filteredConversations.map(conversation => {
                                const selected =
                                    conversation.userId === selectedUserId

                                return (
                                    <button
                                        key={conversation.userId}
                                        type="button"
                                        aria-current={selected ? "page" : undefined}
                                        onClick={() =>
                                            openConversation(conversation.userId)
                                        }
                                        className={`
                                            relative flex w-full items-center
                                            gap-2.5 rounded-lg px-2.5 py-3
                                            text-left transition-colors
                                            duration-150
                                            ${selected
                                            ? "bg-accent text-accent-foreground"
                                            : "hover:bg-muted"}
                                        `}
                                    >
                                        {selected && (
                                            <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-primary" />
                                        )}

                                        <ConversationAvatar
                                            conversation={conversation}
                                        />

                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-center justify-between gap-2">
                                                <p className="truncate text-sm font-medium">
                                                    {getDisplayName(conversation)}
                                                </p>

                                                {conversation.lastMessage && (
                                                    <span className="shrink-0 text-[10px] text-muted-foreground">
                                                        {formatConversationTime(
                                                            conversation.lastMessage.createdAt,
                                                        )}
                                                    </span>
                                                )}
                                            </div>

                                            <p className="mt-1 truncate text-xs text-muted-foreground">
                                                {conversation.lastMessage
                                                    ? `${
                                                        conversation.lastMessage.senderId
                                                        === currentUserId
                                                            ? "You: "
                                                            : ""
                                                    }${conversation.lastMessage.content}`
                                                    : "No messages yet"}
                                            </p>
                                        </div>
                                    </button>
                                )
                            })}
                        </div>
                    )}
                </div>

                <div className="border-t p-3">
                    <Button
                        variant="ghost"
                        className="w-full justify-start text-muted-foreground"
                        render={<Link to="/friends" />}
                    >
                        <UserRound />
                        Manage friends
                    </Button>
                </div>
            </aside>

            {/* Conversation workspace */}

            {selectedConversation ? (
                <section className="flex min-h-0 min-w-0 flex-1 flex-col">
                    <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b bg-card px-3 sm:px-5">
                        <div className="flex min-w-0 items-center gap-3">
                            <Button
                                size="icon"
                                variant="ghost"
                                className="shrink-0 md:hidden"
                                aria-label="Back to conversations"
                                onClick={closeConversationOnMobile}
                            >
                                <ArrowLeft />
                            </Button>

                            <ConversationAvatar
                                conversation={selectedConversation}
                            />

                            <div className="min-w-0">
                                <h2 className="truncate text-sm font-semibold sm:text-base">
                                    {getDisplayName(selectedConversation)}
                                </h2>

                                <p className="truncate text-xs text-muted-foreground">
                                    @{selectedConversation.username}
                                </p>
                            </div>
                        </div>

                        <div
                            className="flex shrink-0 items-center gap-1.5 text-[11px] text-muted-foreground"
                            title="Realtime connection status"
                        >
                            <span
                                className={`size-1.5 rounded-full ${
                                    connected
                                        ? "bg-success"
                                        : "bg-warning"
                                }`}
                            />

                            <span className="hidden sm:inline">
                                {connected
                                    ? "Connected"
                                    : "Connecting..."}
                            </span>
                        </div>
                    </header>

                    {/* Messages */}

                    <div className="min-h-0 flex-1 overflow-y-auto px-3 py-5 sm:px-6">
                        {messageState.userId === selectedUserId
                            && messageState.hasMore && (
                                <div className="mb-5 flex justify-center">
                                    <Button
                                        size="sm"
                                        variant="outline"
                                        disabled={loadingOlder}
                                        onClick={() =>
                                            void loadOlderMessages()
                                        }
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

                        {loadingMessages ? (
                            <div className="flex h-full items-center justify-center gap-2 text-sm text-muted-foreground">
                                <Loader2 className="size-4 animate-spin motion-reduce:animate-none" />
                                Loading messages...
                            </div>
                        ) : visibleMessages.length === 0 ? (
                            <div className="flex h-full items-center justify-center">
                                <div className="max-w-sm text-center">
                                    <div className="icon-tile icon-tile-primary mx-auto mb-4 size-14 rounded-xl">
                                        <MessageCircle className="size-6" />
                                    </div>

                                    <p className="font-semibold">
                                        {error
                                            ? "Conversation unavailable"
                                            : "Start a conversation"}
                                    </p>

                                    <p className="mt-2 text-sm text-muted-foreground">
                                        {error
                                            ? "Check your connection."
                                            : `Send a message to ${getDisplayName(selectedConversation)}.`}
                                    </p>
                                </div>
                            </div>
                        ) : (
                            <div className="space-y-4">
                                {visibleMessages.map((chatMessage, index) => {
                                    const ownMessage =
                                        chatMessage.senderId === currentUserId

                                    const dateLabel =
                                        formatMessageDate(
                                            chatMessage.createdAt,
                                        )

                                    const showDate =
                                        index === 0
                                        || dateLabel !== formatMessageDate(
                                            visibleMessages[index - 1].createdAt,
                                        )

                                    return (
                                        <div key={chatMessage.id}>
                                            {showDate && (
                                                <div className="mb-5 flex items-center gap-3">
                                                    <div className="h-px flex-1 bg-border" />

                                                    <span className="text-[11px] font-medium text-muted-foreground">
                                                        {dateLabel}
                                                    </span>

                                                    <div className="h-px flex-1 bg-border" />
                                                </div>
                                            )}

                                            <div
                                                className={`flex items-end gap-2 ${
                                                    ownMessage
                                                        ? "justify-end"
                                                        : "justify-start"
                                                }`}
                                            >
                                                {!ownMessage && (
                                                    <div className="mb-5 hidden sm:block">
                                                        <ConversationAvatar
                                                            conversation={selectedConversation}
                                                        />
                                                    </div>
                                                )}

                                                <div
                                                    className={`flex min-w-0 max-w-[82%] flex-col sm:max-w-[72%] ${
                                                        ownMessage
                                                            ? "items-end"
                                                            : "items-start"
                                                    }`}
                                                >
                                                    <div
                                                        className={`max-w-full whitespace-pre-wrap break-words rounded-xl px-3.5 py-2.5 text-sm leading-relaxed ${
                                                            ownMessage
                                                                ? "rounded-br-sm bg-primary text-primary-foreground"
                                                                : "rounded-bl-sm border bg-card text-card-foreground"
                                                        }`}
                                                    >
                                                        {chatMessage.content}
                                                    </div>

                                                    <time
                                                        dateTime={chatMessage.createdAt}
                                                        className="mt-1 px-1 text-[10px] text-muted-foreground"
                                                    >
                                                        {formatMessageTime(
                                                            chatMessage.createdAt,
                                                        )}
                                                    </time>
                                                </div>
                                            </div>
                                        </div>
                                    )
                                })}

                                <div ref={bottomRef} />
                            </div>
                        )}
                    </div>

                    {/* Composer */}

                    <div className="shrink-0 px-3 pb-4 pt-2 sm:px-5">
                        {error && (
                            <div
                                role="alert"
                                className="mb-2 rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2 text-xs text-destructive"
                            >
                                {error}
                            </div>
                        )}

                        <form
                            onSubmit={handleSubmit}
                            className="flex items-center gap-2 rounded-xl border bg-card p-2 transition-colors focus-within:border-ring/60"
                        >
                            <Input
                                value={message}
                                maxLength={2000}
                                autoComplete="off"
                                aria-label="Write a direct message"
                                placeholder={`Message ${getDisplayName(selectedConversation)}...`}
                                disabled={sending || loadingMessages}
                                className="
                                    h-10 min-w-0 flex-1
                                    border-transparent bg-transparent
                                    px-3 shadow-none
                                    focus-visible:border-transparent
                                    focus-visible:ring-0
                                    dark:bg-transparent
                                "
                                onChange={event =>
                                    setMessage(event.target.value)
                                }
                            />

                            <Button
                                type="submit"
                                size="icon"
                                className="size-9 shrink-0"
                                disabled={
                                    sending
                                    || loadingMessages
                                    || !message.trim()
                                }
                                aria-label="Send message"
                                title="Send message"
                            >
                                {sending ? (
                                    <Loader2 className="animate-spin motion-reduce:animate-none" />
                                ) : (
                                    <Send />
                                )}
                            </Button>
                        </form>

                        <div className="mt-2 hidden items-center justify-between px-1 text-[10px] text-muted-foreground sm:flex">
                            <span>Enter to send</span>

                            <span className="tabular-nums">
                                {message.length}/2000
                            </span>
                        </div>
                    </div>
                </section>
            ) : (
                <section className="hidden min-w-0 flex-1 items-center justify-center px-6 md:flex">
                    <div className="max-w-sm text-center">
                        <div className="icon-tile icon-tile-primary mx-auto mb-4 size-16 rounded-2xl">
                            <MessageCircle className="size-7" />
                        </div>

                        <h2 className="text-lg font-semibold">
                            Your messages
                        </h2>

                        <p className="mt-2 text-sm text-muted-foreground">
                            Select a friend to start chatting.
                        </p>
                    </div>
                </section>
            )}
        </div>
    )
}
