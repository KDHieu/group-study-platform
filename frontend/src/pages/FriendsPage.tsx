import {
    Check,
    Clock3,
    Inbox,
    LoaderCircle,
    MessageCircle,
    Search,
    UserMinus,
    UserPlus,
    Users,
    X,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import { Link } from "react-router-dom"

import {
    acceptFriendRequest,
    cancelFriendRequest,
    getFriends,
    getIncomingRequests,
    getOutgoingRequests,
    rejectFriendRequest,
    removeFriend,
    searchUsers,
    sendFriendRequest,
} from "@/api/friendsApi"

import { resolveAvatarUrl } from "@/api/profileApi"

import {
    Avatar,
    AvatarFallback,
    AvatarImage,
} from "@/components/ui/avatar"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import type {
    Friend,
    FriendRequest,
    FriendUser,
    UserSearchResult,
} from "@/types/friend"

type FriendsView =
    | "ALL"
    | "INCOMING"
    | "SENT"
    | "ADD"

type Person = FriendUser | UserSearchResult

const avatarColors = [
    "bg-primary/12 text-primary",
    "bg-info/12 text-info",
    "bg-success/12 text-success",
    "bg-streak/12 text-streak",
    "bg-violet-500/12 text-violet-700 dark:text-violet-300",
]

function getInitials(name: string): string {
    const parts = name.trim().split(/\s+/).filter(Boolean)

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

function getAvatarColor(id: string) {
    let hash = 0

    for (let index = 0; index < id.length; index++) {
        hash = (
            Math.imul(31, hash)
            + id.charCodeAt(index)
        ) >>> 0
    }

    return avatarColors[hash % avatarColors.length]
}

function PersonIdentity({
                            user,
                        }: {
    user: Person
}) {
    const name =
        user.displayName?.trim()
        || user.username

    return (
        <div className="flex min-w-0 flex-1 items-center gap-3">
            <Avatar className="size-11 shrink-0">
                <AvatarImage
                    src={
                        resolveAvatarUrl(user.avatarUrl)
                        ?? undefined
                    }
                    alt={name}
                />

                <AvatarFallback
                    className={`text-sm font-semibold ${getAvatarColor(user.id)}`}
                >
                    {getInitials(name)}
                </AvatarFallback>
            </Avatar>

            <div className="min-w-0">
                <p className="truncate text-sm font-semibold">
                    {name}
                </p>

                <p className="mt-0.5 truncate text-xs text-muted-foreground">
                    @{user.username}
                </p>
            </div>
        </div>
    )
}

export default function FriendsPage() {
    const [view, setView] =
        useState<FriendsView>("ALL")

    const [friends, setFriends] =
        useState<Friend[]>([])

    const [incoming, setIncoming] =
        useState<FriendRequest[]>([])

    const [outgoing, setOutgoing] =
        useState<FriendRequest[]>([])

    const [searchResults, setSearchResults] =
        useState<UserSearchResult[]>([])

    const [query, setQuery] =
        useState("")

    const [friendFilter, setFriendFilter] =
        useState("")

    const [searched, setSearched] =
        useState(false)

    const [isLoading, setIsLoading] =
        useState(true)

    const [isSearching, setIsSearching] =
        useState(false)

    const [activeAction, setActiveAction] =
        useState<string | null>(null)

    const [error, setError] =
        useState<string | null>(null)

    const [dataLoaded, setDataLoaded] =
        useState(false)

    async function loadFriendData() {
        const [
            friendData,
            incomingData,
            outgoingData,
        ] = await Promise.all([
            getFriends(),
            getIncomingRequests(),
            getOutgoingRequests(),
        ])

        setFriends(friendData)
        setIncoming(incomingData)
        setOutgoing(outgoingData)
        setDataLoaded(true)
    }

    async function refreshData() {
        try {
            setIsLoading(true)
            setError(null)

            await loadFriendData()

        } catch {
            setError("Unable to load friend information.")

        } finally {
            setIsLoading(false)
        }
    }

    useEffect(() => {
        let cancelled = false

        Promise.all([
            getFriends(),
            getIncomingRequests(),
            getOutgoingRequests(),
        ])
            .then(([
                       friendData,
                       incomingData,
                       outgoingData,
                   ]) => {
                if (cancelled) return

                setFriends(friendData)
                setIncoming(incomingData)
                setOutgoing(outgoingData)
                setDataLoaded(true)
            })
            .catch(() => {
                if (cancelled) return

                setError(
                    "Unable to load friend information.",
                )
            })
            .finally(() => {
                if (!cancelled) {
                    setIsLoading(false)
                }
            })

        return () => {
            cancelled = true
        }
    }, [])

    async function handleSearch() {
        const normalizedQuery = query.trim()

        if (!normalizedQuery || isSearching) {
            return
        }

        try {
            setIsSearching(true)
            setError(null)
            setSearched(false)

            const result =
                await searchUsers(
                    normalizedQuery,
                    0,
                    10,
                )

            setSearchResults(result.content)
            setSearched(true)

        } catch {
            setSearchResults([])
            setError("Unable to search users.")

        } finally {
            setIsSearching(false)
        }
    }

    async function runAction(
        actionKey: string,
        action: () => Promise<unknown>,
    ) {
        if (activeAction !== null) {
            return
        }

        try {
            setActiveAction(actionKey)
            setError(null)

            await action()

            try {
                await loadFriendData()

            } catch {
                setDataLoaded(false)

                setError(
                    "The action was completed, but friend information could not be refreshed.",
                )
            }

        } catch {
            setError(
                "The requested friend action could not be completed.",
            )

        } finally {
            setActiveAction(null)
        }
    }

    function isFriend(userId: string) {
        return friends.some(
            item => item.friend.id === userId,
        )
    }

    function findOutgoing(userId: string) {
        return outgoing.find(
            request => request.addressee.id === userId,
        )
    }

    function findIncoming(userId: string) {
        return incoming.find(
            request => request.requester.id === userId,
        )
    }

    const filteredFriends = friends.filter(item => {
        const normalized =
            friendFilter.trim().toLowerCase()

        return (
            item.friend.username.toLowerCase().includes(normalized)
            || (item.friend.displayName ?? "")
                .toLowerCase()
                .includes(normalized)
        )
    })

    const tabs = [
        {
            key: "ALL",
            label: "All friends",
            icon: Users,
            count: friends.length,
        },
        {
            key: "INCOMING",
            label: "Incoming",
            icon: Inbox,
            count: incoming.length,
        },
        {
            key: "SENT",
            label: "Sent",
            icon: Clock3,
            count: outgoing.length,
        },
    ] as const

    const actionDisabled =
        activeAction !== null || !dataLoaded

    return (
        <div className="section-enter space-y-6">

            {/* Page heading */}

            <section className="flex flex-wrap items-center justify-between gap-4">
                <div>
                    <h1 className="page-heading">
                        Friends
                    </h1>

                    <p className="page-description">
                        Connect with people and manage your friendships.
                    </p>
                </div>

                <Button
                    size="lg"
                    onClick={() => setView("ADD")}
                >
                    <UserPlus />
                    Add friends
                </Button>
            </section>

            {/* Navigation */}

            <div className="flex flex-wrap items-center gap-1.5 border-b pb-3">
                {tabs.map(tab => (
                    <Button
                        key={tab.key}
                        variant="ghost"
                        aria-pressed={view === tab.key}
                        onClick={() => setView(tab.key)}
                        className={
                            view === tab.key
                                ? "bg-accent text-accent-foreground"
                                : "text-muted-foreground"
                        }
                    >
                        <tab.icon />

                        {tab.label}

                        {!isLoading && dataLoaded && (
                            <span
                                className={`ml-0.5 rounded px-1.5 py-0.5 text-[10px] tabular-nums ${
                                    tab.key === "INCOMING" && tab.count > 0
                                        ? "bg-primary text-primary-foreground"
                                        : "bg-muted text-muted-foreground"
                                }`}
                            >
                                {tab.count}
                            </span>
                        )}
                    </Button>
                ))}

                <Button
                    variant="ghost"
                    aria-pressed={view === "ADD"}
                    onClick={() => setView("ADD")}
                    className={
                        view === "ADD"
                            ? "bg-accent text-accent-foreground"
                            : "text-muted-foreground"
                    }
                >
                    <UserPlus />
                    Find people
                </Button>
            </div>

            {error && (
                <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/25 bg-destructive/5 p-3"
                >
                    <p className="text-sm text-destructive">
                        {error}
                    </p>

                    <Button
                        variant="outline"
                        size="sm"
                        disabled={
                            isLoading || activeAction !== null
                        }
                        onClick={() => void refreshData()}
                    >
                        Refresh
                    </Button>
                </div>
            )}

            {isLoading ? (
                <div className="space-y-3">
                    {[0, 1, 2, 3].map(index => (
                        <Skeleton
                            key={index}
                            className="h-20 w-full rounded-xl"
                        />
                    ))}
                </div>
            ) : !dataLoaded ? (
                <Card>
                    <CardContent className="py-10 text-center text-sm text-muted-foreground">
                        Friend information is unavailable.
                    </CardContent>
                </Card>
            ) : view === "ALL" ? (

                /* Friends list */

                <Card className="gap-4">
                    <CardHeader>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                            <div>
                                <CardTitle>
                                    Your friends
                                </CardTitle>

                                <CardDescription className="mt-1">
                                    {friends.length}{" "}
                                    {friends.length === 1
                                        ? "friend"
                                        : "friends"}
                                </CardDescription>
                            </div>

                            <div className="relative w-full sm:w-64">
                                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

                                <Input
                                    value={friendFilter}
                                    aria-label="Search your friends"
                                    placeholder="Search your friends..."
                                    className="h-9 bg-background pl-9"
                                    onChange={event =>
                                        setFriendFilter(event.target.value)
                                    }
                                />
                            </div>
                        </div>
                    </CardHeader>

                    <CardContent>
                        {filteredFriends.length === 0 ? (
                            <div className="flex flex-col items-center gap-3 py-12 text-center">
                                <div className="icon-tile icon-tile-primary size-14">
                                    <Users className="size-6" />
                                </div>

                                <h3 className="font-semibold">
                                    {friendFilter
                                        ? "No matching friends"
                                        : "No friends yet"}
                                </h3>

                                <p className="text-sm text-muted-foreground">
                                    {friendFilter
                                        ? "Try a different search term."
                                        : "Find someone to start your first conversation."}
                                </p>

                                {!friendFilter && (
                                    <Button
                                        onClick={() => setView("ADD")}
                                    >
                                        <UserPlus />
                                        Find people
                                    </Button>
                                )}
                            </div>
                        ) : (
                            <div className="divide-y">
                                {filteredFriends.map(item => (
                                    <div
                                        key={item.relationshipId}
                                        className="flex flex-wrap items-center gap-3 rounded-md px-1 py-3 transition-colors hover:bg-muted/40"
                                    >
                                        <PersonIdentity
                                            user={item.friend}
                                        />

                                        <div className="flex shrink-0 items-center gap-1.5">
                                            <Button
                                                variant="secondary"
                                                render={
                                                    <Link
                                                        to={`/messages/${item.friend.id}`}
                                                    />
                                                }
                                            >
                                                <MessageCircle />

                                                <span className="hidden sm:inline">
                                                    Message
                                                </span>
                                            </Button>

                                            <Button
                                                size="icon"
                                                variant="ghost"
                                                title="Remove friend"
                                                aria-label={`Remove ${item.friend.username}`}
                                                disabled={actionDisabled}
                                                className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                                                onClick={() => {
                                                    const confirmed =
                                                        window.confirm(
                                                            `Remove ${item.friend.username} from your friends?`,
                                                        )

                                                    if (confirmed) {
                                                        void runAction(
                                                            `remove:${item.friend.id}`,
                                                            () => removeFriend(
                                                                item.friend.id,
                                                            ),
                                                        )
                                                    }
                                                }}
                                            >
                                                {activeAction === `remove:${item.friend.id}` ? (
                                                    <LoaderCircle className="animate-spin motion-reduce:animate-none" />
                                                ) : (
                                                    <UserMinus />
                                                )}
                                            </Button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </CardContent>
                </Card>
            ) : view === "INCOMING" ? (

                /* Incoming requests */

                <Card>
                    <CardHeader>
                        <CardTitle>
                            Friend requests
                        </CardTitle>

                        <CardDescription>
                            Requests waiting for your response.
                        </CardDescription>
                    </CardHeader>

                    <CardContent>
                        {incoming.length === 0 ? (
                            <div className="flex flex-col items-center gap-3 py-12 text-center">
                                <div className="icon-tile icon-tile-info size-12">
                                    <Inbox className="size-6" />
                                </div>

                                <p className="text-sm font-medium">
                                    No incoming requests
                                </p>

                                <p className="text-xs text-muted-foreground">
                                    New friend requests will appear here.
                                </p>
                            </div>
                        ) : (
                            <div className="divide-y">
                                {incoming.map(request => (
                                    <div
                                        key={request.id}
                                        className="flex flex-wrap items-center gap-3 px-1 py-3"
                                    >
                                        <PersonIdentity
                                            user={request.requester}
                                        />

                                        <div className="flex shrink-0 gap-2">
                                            <Button
                                                disabled={actionDisabled}
                                                onClick={() =>
                                                    void runAction(
                                                        `accept:${request.id}`,
                                                        () => acceptFriendRequest(
                                                            request.id,
                                                        ),
                                                    )
                                                }
                                            >
                                                <Check />
                                                Accept
                                            </Button>

                                            <Button
                                                variant="outline"
                                                disabled={actionDisabled}
                                                onClick={() =>
                                                    void runAction(
                                                        `reject:${request.id}`,
                                                        () => rejectFriendRequest(
                                                            request.id,
                                                        ),
                                                    )
                                                }
                                            >
                                                <X />
                                                Decline
                                            </Button>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        )}
                    </CardContent>
                </Card>
            ) : view === "SENT" ? (

                /* Outgoing requests */

                <Card>
                    <CardHeader>
                        <CardTitle>
                            Sent requests
                        </CardTitle>

                        <CardDescription>
                            Friend requests waiting for another user's response.
                        </CardDescription>
                    </CardHeader>

                    <CardContent>
                        {outgoing.length === 0 ? (
                            <div className="flex flex-col items-center gap-3 py-12 text-center">
                                <div className="icon-tile icon-tile-primary size-12">
                                    <Clock3 className="size-6" />
                                </div>

                                <p className="text-sm font-medium">
                                    No pending sent requests
                                </p>
                            </div>
                        ) : (
                            <div className="divide-y">
                                {outgoing.map(request => (
                                    <div
                                        key={request.id}
                                        className="flex flex-wrap items-center gap-3 px-1 py-3"
                                    >
                                        <PersonIdentity
                                            user={request.addressee}
                                        />

                                        <span className="hidden text-xs text-muted-foreground sm:inline">
                                            Pending
                                        </span>

                                        <Button
                                            variant="outline"
                                            size="sm"
                                            disabled={actionDisabled}
                                            onClick={() =>
                                                void runAction(
                                                    `cancel:${request.id}`,
                                                    () => cancelFriendRequest(
                                                        request.id,
                                                    ),
                                                )
                                            }
                                        >
                                            <X />
                                            Cancel
                                        </Button>
                                    </div>
                                ))}
                            </div>
                        )}
                    </CardContent>
                </Card>
            ) : (

                /* Find people */

                <Card>
                    <CardHeader>
                        <div className="flex items-center gap-3">
                            <div className="icon-tile icon-tile-primary">
                                <UserPlus className="size-5" />
                            </div>

                            <div>
                                <CardTitle>
                                    Find people
                                </CardTitle>

                                <CardDescription className="mt-1">
                                    Search by username or display name.
                                </CardDescription>
                            </div>
                        </div>
                    </CardHeader>

                    <CardContent className="space-y-5">
                        <form
                            className="flex max-w-lg gap-2"
                            onSubmit={event => {
                                event.preventDefault()
                                void handleSearch()
                            }}
                        >
                            <div className="relative min-w-0 flex-1">
                                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

                                <Input
                                    value={query}
                                    disabled={isSearching}
                                    className="h-9 bg-background pl-9"
                                    placeholder="Search users..."
                                    aria-label="Search users"
                                    onChange={event => {
                                        setQuery(event.target.value)
                                        setSearched(false)
                                        setSearchResults([])
                                    }}
                                />
                            </div>

                            <Button
                                type="submit"
                                size="lg"
                                disabled={
                                    isSearching || !query.trim()
                                }
                            >
                                {isSearching ? (
                                    <LoaderCircle className="animate-spin motion-reduce:animate-none" />
                                ) : (
                                    <Search />
                                )}

                                Search
                            </Button>
                        </form>

                        {isSearching ? (
                            <div className="space-y-2">
                                {[0, 1, 2].map(index => (
                                    <Skeleton
                                        key={index}
                                        className="h-16 rounded-lg"
                                    />
                                ))}
                            </div>
                        ) : searchResults.length > 0 ? (
                            <div className="divide-y">
                                {searchResults.map(person => {
                                    const friend = isFriend(person.id)

                                    const sentRequest =
                                        findOutgoing(person.id)

                                    const receivedRequest =
                                        findIncoming(person.id)

                                    return (
                                        <div
                                            key={person.id}
                                            className="flex flex-wrap items-center gap-3 px-1 py-3"
                                        >
                                            <PersonIdentity
                                                user={person}
                                            />

                                            {friend ? (
                                                <Button
                                                    variant="secondary"
                                                    render={
                                                        <Link
                                                            to={`/messages/${person.id}`}
                                                        />
                                                    }
                                                >
                                                    <MessageCircle />
                                                    Message
                                                </Button>
                                            ) : sentRequest ? (
                                                <Button
                                                    variant="outline"
                                                    disabled
                                                >
                                                    <Clock3 />
                                                    Request sent
                                                </Button>
                                            ) : receivedRequest ? (
                                                <Button
                                                    disabled={actionDisabled}
                                                    onClick={() =>
                                                        void runAction(
                                                            `accept:${receivedRequest.id}`,
                                                            () => acceptFriendRequest(
                                                                receivedRequest.id,
                                                            ),
                                                        )
                                                    }
                                                >
                                                    <Check />
                                                    Accept
                                                </Button>
                                            ) : (
                                                <Button
                                                    disabled={actionDisabled}
                                                    onClick={() =>
                                                        void runAction(
                                                            `send:${person.id}`,
                                                            () => sendFriendRequest(person.id),
                                                        )
                                                    }
                                                >
                                                    {activeAction === `send:${person.id}` ? (
                                                        <LoaderCircle className="animate-spin motion-reduce:animate-none" />
                                                    ) : (
                                                        <UserPlus />
                                                    )}

                                                    Add friend
                                                </Button>
                                            )}
                                        </div>
                                    )
                                })}
                            </div>
                        ) : searched ? (
                            <p className="py-6 text-center text-sm text-muted-foreground">
                                No users found.
                            </p>
                        ) : null}
                    </CardContent>
                </Card>
            )}
        </div>
    )
}
