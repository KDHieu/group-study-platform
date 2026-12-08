import {
    ArrowLeft,
    BookOpen,
    Globe2,
    Info,
    Lock,
    MessageCircle,
    Search,
    Users,
    Video,
    X,
} from "lucide-react"

import {
    useEffect,
    useMemo,
    useState,
} from "react"

import {
    Link,
    useNavigate,
    useParams,
} from "react-router-dom"

import { getApiErrorMessage } from "@/api/error"

import {
    getGroupMembers,
    getMyGroups,
} from "@/api/groups"

import { useAuth } from "@/auth/useAuth"
import { useCall } from "@/call/call-context"

import GroupChat from "@/components/chat/GroupChat"
import GroupIdentity from "@/components/groups/GroupIdentity"
import CallRoomsPanel from "@/components/video/CallRoomsPanel"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"

import {
    Avatar,
    AvatarFallback,
} from "@/components/ui/avatar"

import {
    Dialog,
    DialogContent,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog"

import type { CallRoom } from "@/types/callRoom"

import type {
    GroupMember,
    StudyGroup,
} from "@/types/group"

interface MemberState {
    groupId: string | null
    items: GroupMember[]
    error?: boolean
}

function getInitials(name: string) {
    const words = name.trim().split(/\s+/).filter(Boolean)

    if (words.length === 0) {
        return "SG"
    }

    if (words.length === 1) {
        return words[0].slice(0, 2).toUpperCase()
    }

    return (
        words[0][0]
        + words[words.length - 1][0]
    ).toUpperCase()
}

export default function StudyRoomsPage() {
    const { groupId } = useParams()
    const navigate = useNavigate()
    const { user } = useAuth()

    const {
        activeCall,
        error: callError,
        joinCall,
        leaveCall,
        clearCallError,
    } = useCall()

    const [groups, setGroups] =
        useState<StudyGroup[]>([])

    const [memberState, setMemberState] =
        useState<MemberState>({
            groupId: null,
            items: [],
        })

    const [search, setSearch] =
        useState("")

    const [loading, setLoading] =
        useState(true)

    const [infoOpen, setInfoOpen] =
        useState(false)

    const [callRoomsOpen, setCallRoomsOpen] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [retryKey, setRetryKey] =
        useState(0)

    useEffect(() => {
        let cancelled = false

        async function loadRooms() {
            try {
                setLoading(true)
                setError(null)

                const response =
                    await getMyGroups("", 0, 100)

                if (!cancelled) {
                    setGroups(response.content)
                }
            } catch (error) {
                if (!cancelled) {
                    setGroups([])

                    setError(
                        getApiErrorMessage(
                            error,
                            "Could not load your study rooms.",
                        ),
                    )
                }
            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadRooms()

        return () => {
            cancelled = true
        }
    }, [retryKey])

    const selectedGroup = useMemo(
        () =>
            groups.find(group => group.id === groupId)
            ?? null,
        [groups, groupId],
    )

    const selectedGroupId =
        selectedGroup?.id ?? null

    const members =
        memberState.groupId === selectedGroupId
            ? memberState.items
            : []

    const membersLoading =
        selectedGroupId !== null
        && memberState.groupId !== selectedGroupId

    const membersError =
        memberState.groupId === selectedGroupId
        && memberState.error === true

    const filteredGroups = useMemo(() => {
        const normalized = search.trim().toLowerCase()

        if (!normalized) {
            return groups
        }

        return groups.filter(group =>
            group.name.toLowerCase().includes(normalized),
        )
    }, [groups, search])

    useEffect(() => {
        if (!selectedGroupId) {
            return
        }

        const currentGroupId = selectedGroupId

        let cancelled = false

        async function loadMembers() {
            try {
                const response =
                    await getGroupMembers(currentGroupId)

                if (!cancelled) {
                    setMemberState({
                        groupId: currentGroupId,
                        items: response,
                    })
                }
            } catch {
                if (!cancelled) {
                    setMemberState({
                        groupId: currentGroupId,
                        items: [],
                        error: true,
                    })
                }
            }
        }

        void loadMembers()

        return () => {
            cancelled = true
        }
    }, [selectedGroupId])

    function openRoom(id: string) {
        setInfoOpen(false)
        setCallRoomsOpen(false)

        navigate(`/rooms/${id}`)
    }

    function closeRoomOnMobile() {
        setInfoOpen(false)
        setCallRoomsOpen(false)

        navigate("/rooms")
    }

    function openCallRooms() {
        clearCallError()
        setCallRoomsOpen(true)
    }

    function handleCallRoomsOpenChange(open: boolean) {
        setCallRoomsOpen(open)

        if (!open) {
            clearCallError()
        }
    }

    async function handleJoinCallRoom(callRoom: CallRoom) {
        if (!selectedGroup) {
            return
        }

        const currentGroupId = selectedGroup.id
        const currentCall = activeCall

        const alreadyInSameCall =
            currentCall?.groupId === currentGroupId
            && currentCall.callRoomId === callRoom.id

        if (alreadyInSameCall) {
            const joined =
                await joinCall(currentGroupId, callRoom)

            if (joined) {
                setCallRoomsOpen(false)
            }

            return
        }

        if (currentCall) {
            const shouldSwitch = window.confirm(
                `You are currently in "${currentCall.callRoomName}". Switch to "${callRoom.name}"?`,
            )

            if (!shouldSwitch) {
                return
            }

            leaveCall()
        }

        const joined =
            await joinCall(currentGroupId, callRoom)

        if (joined) {
            setCallRoomsOpen(false)
        }
    }

    const currentGroupHasActiveCall =
        selectedGroup !== null
        && activeCall?.groupId === selectedGroup.id

    return (
        <div className="relative flex h-full min-h-0 min-w-0 overflow-hidden bg-background">

            {/* Study room navigation */}

            <aside
                className={`
                    shrink-0 flex-col border-r bg-card
                    ${selectedGroup
                    ? "hidden md:flex md:w-56 lg:w-64 2xl:w-72"
                    : "flex w-full md:w-56 lg:w-64 2xl:w-72"}
                `}
            >
                <div className="space-y-4 border-b px-4 py-4">
                    <div className="flex items-center gap-2.5">
                        <div className="icon-tile icon-tile-primary size-9">
                            <BookOpen className="size-4" />
                        </div>

                        <div className="min-w-0">
                            <h1 className="text-base font-semibold tracking-tight">
                                Study rooms
                            </h1>

                            <p className="text-xs text-muted-foreground">
                                Group conversations
                            </p>
                        </div>
                    </div>

                    <div className="relative">
                        <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />

                        <Input
                            value={search}
                            onChange={event =>
                                setSearch(event.target.value)
                            }
                            placeholder="Search rooms..."
                            aria-label="Search study rooms"
                            className="h-9 bg-background pl-9"
                        />
                    </div>
                </div>

                <div className="min-h-0 flex-1 overflow-y-auto px-2 py-3">
                    <div className="mb-2 flex items-center justify-between px-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                            Your rooms
                        </span>

                        {!loading && !error && (
                            <span className="text-xs tabular-nums text-muted-foreground">
                                {filteredGroups.length}
                            </span>
                        )}
                    </div>

                    {loading ? (
                        <div className="space-y-2">
                            {[0, 1, 2, 3].map(index => (
                                <Skeleton
                                    key={index}
                                    className="h-14 w-full rounded-lg"
                                />
                            ))}
                        </div>
                    ) : error ? (
                        <div className="space-y-3 px-3 py-5 text-sm">
                            <p className="text-destructive">
                                {error}
                            </p>

                            <Button
                                variant="outline"
                                onClick={() =>
                                    setRetryKey(value => value + 1)
                                }
                            >
                                Try again
                            </Button>
                        </div>
                    ) : filteredGroups.length === 0 ? (
                        <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
                            <div className="icon-tile icon-tile-primary size-12">
                                <MessageCircle className="size-6" />
                            </div>

                            <p className="text-sm font-medium">
                                {search
                                    ? "No rooms found"
                                    : "No study rooms yet"}
                            </p>

                            <p className="text-xs leading-relaxed text-muted-foreground">
                                {search
                                    ? "Try another search term."
                                    : "Join a study group to start chatting."}
                            </p>

                            {!search && (
                                <Button
                                    size="sm"
                                    variant="outline"
                                    render={<Link to="/groups" />}
                                >
                                    Browse groups
                                </Button>
                            )}
                        </div>
                    ) : (
                        <div className="space-y-1">
                            {filteredGroups.map(group => {
                                const active =
                                    group.id === groupId

                                const inCall =
                                    activeCall?.groupId === group.id

                                return (
                                    <button
                                        key={group.id}
                                        type="button"
                                        aria-current={active ? "page" : undefined}
                                        onClick={() => openRoom(group.id)}
                                        className={`
                                            relative flex w-full
                                            items-center gap-2.5
                                            rounded-lg px-2.5 py-2.5
                                            text-left transition-colors
                                            duration-150
                                            ${active
                                            ? "bg-accent text-accent-foreground"
                                            : "hover:bg-muted"}
                                        `}
                                    >
                                        {active && (
                                            <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-primary" />
                                        )}

                                        <GroupIdentity
                                            id={group.id}
                                            name={group.name}
                                            size="md"
                                        />

                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-center gap-1.5">
                                                <p className="truncate text-sm font-medium">
                                                    {group.name}
                                                </p>

                                                {group.visibility === "PRIVATE" && (
                                                    <Lock className="size-3 shrink-0 text-muted-foreground" />
                                                )}

                                                {inCall && (
                                                    <span
                                                        className="size-2 shrink-0 rounded-full bg-success"
                                                        title="Active call"
                                                    />
                                                )}
                                            </div>

                                            <p className="mt-0.5 truncate text-xs text-muted-foreground">
                                                {inCall
                                                    ? `In call: ${activeCall?.callRoomName}`
                                                    : group.description
                                                    || `Created by ${group.ownerUsername}`}
                                            </p>
                                        </div>
                                    </button>
                                )
                            })}
                        </div>
                    )}
                </div>

                <div className="border-t px-3 py-3">
                    <Button
                        variant="ghost"
                        className="w-full justify-start text-muted-foreground"
                        render={<Link to="/groups" />}
                    >
                        <Users />
                        Browse study groups
                    </Button>
                </div>
            </aside>

            {/* Main conversation */}

            {!selectedGroup ? (
                <section className="hidden min-w-0 flex-1 items-center justify-center px-6 md:flex">
                    <div className="max-w-sm text-center">
                        <div className="icon-tile icon-tile-primary mx-auto mb-4 size-16 rounded-2xl">
                            <MessageCircle className="size-7" />
                        </div>

                        <h2 className="text-lg font-semibold">
                            Select a study room
                        </h2>

                        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                            Choose a study group from the sidebar to
                            view messages and join conversations.
                        </p>
                    </div>
                </section>
            ) : (
                <>
                    <section className="flex min-w-0 flex-1 flex-col">
                        <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b bg-card px-3 sm:px-5">
                            <div className="flex min-w-0 items-center gap-2 sm:gap-3">
                                <Button
                                    size="icon"
                                    variant="ghost"
                                    className="shrink-0 md:hidden"
                                    aria-label="Back to study rooms"
                                    onClick={closeRoomOnMobile}
                                >
                                    <ArrowLeft />
                                </Button>

                                <GroupIdentity
                                    id={selectedGroup.id}
                                    name={selectedGroup.name}
                                    size="md"
                                />

                                <div className="min-w-0">
                                    <h2 className="truncate text-sm font-semibold sm:text-base">
                                        {selectedGroup.name}
                                    </h2>

                                    <p className="truncate text-xs text-muted-foreground">
                                        {currentGroupHasActiveCall
                                            ? `In call: ${activeCall?.callRoomName}`
                                            : membersLoading
                                                ? "Loading members..."
                                                : membersError
                                                    ? "Members unavailable"
                                                    : `${members.length} ${
                                                        members.length === 1
                                                            ? "member"
                                                            : "members"
                                                    }`}
                                    </p>
                                </div>
                            </div>

                            <div className="flex shrink-0 items-center gap-1.5">
                                <Button
                                    variant={
                                        currentGroupHasActiveCall
                                            ? "secondary"
                                            : "default"
                                    }
                                    onClick={openCallRooms}
                                    title="Call rooms"
                                    aria-label="Call rooms"
                                    className={
                                        currentGroupHasActiveCall
                                            ? "bg-success/10 text-success"
                                            : ""
                                    }
                                >
                                    <Video />

                                    <span className="hidden sm:inline">
                                        {currentGroupHasActiveCall
                                            ? "In call"
                                            : "Call rooms"}
                                    </span>
                                </Button>

                                <Button
                                    size="icon"
                                    variant={infoOpen ? "secondary" : "ghost"}
                                    aria-label="Room information"
                                    aria-expanded={infoOpen}
                                    title="Room information"
                                    onClick={() =>
                                        setInfoOpen(current => !current)
                                    }
                                >
                                    <Info />
                                </Button>
                            </div>
                        </header>

                        <div className="min-h-0 flex-1 overflow-hidden">
                            {user?.id && (
                                <GroupChat
                                    key={selectedGroup.id}
                                    groupId={selectedGroup.id}
                                    currentUserId={user.id}
                                />
                            )}
                        </div>
                    </section>

                    {/* Group information */}

                    {infoOpen && (
                        <>
                            <button
                                type="button"
                                aria-label="Close room information"
                                onClick={() => setInfoOpen(false)}
                                className="absolute inset-0 z-20 bg-black/30 xl:hidden"
                            />

                            <aside className="
                                absolute inset-y-0 right-0 z-30
                                flex w-72 max-w-full shrink-0
                                flex-col overflow-y-auto
                                border-l bg-card shadow-lg
                                xl:static xl:z-auto xl:shadow-none
                            ">
                                <div className="flex h-16 shrink-0 items-center justify-between border-b px-4">
                                    <h3 className="text-sm font-semibold">
                                        Room information
                                    </h3>

                                    <Button
                                        size="icon-sm"
                                        variant="ghost"
                                        aria-label="Close room information"
                                        onClick={() => setInfoOpen(false)}
                                    >
                                        <X />
                                    </Button>
                                </div>

                                <div className="flex flex-col items-center gap-3 border-b px-5 py-6 text-center">
                                    <GroupIdentity
                                        id={selectedGroup.id}
                                        name={selectedGroup.name}
                                        size="lg"
                                    />

                                    <h3 className="break-all font-semibold">
                                        {selectedGroup.name}
                                    </h3>

                                    <div className="flex items-center gap-1.5 rounded-md bg-muted px-2 py-1 text-xs text-muted-foreground">
                                        {selectedGroup.visibility === "PRIVATE" ? (
                                            <>
                                                <Lock className="size-3" />
                                                Private group
                                            </>
                                        ) : (
                                            <>
                                                <Globe2 className="size-3" />
                                                Public group
                                            </>
                                        )}
                                    </div>

                                    <p className="break-words text-sm leading-relaxed text-muted-foreground">
                                        {selectedGroup.description
                                            || "No description provided."}
                                    </p>

                                    <Button
                                        variant="outline"
                                        size="sm"
                                        className="w-full"
                                        render={
                                            <Link to={`/groups/${selectedGroup.id}`} />
                                        }
                                    >
                                        View group
                                    </Button>
                                </div>

                                <div className="p-3">
                                    <div className="mb-3 flex items-center gap-2 px-2">
                                        <Users className="size-3.5 text-muted-foreground" />

                                        <h4 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                                            Members
                                        </h4>

                                        {!membersLoading && !membersError && (
                                            <span className="ml-auto text-xs text-muted-foreground">
                                                {members.length}
                                            </span>
                                        )}
                                    </div>

                                    {membersLoading ? (
                                        <div className="space-y-2">
                                            {[0, 1, 2].map(index => (
                                                <Skeleton
                                                    key={index}
                                                    className="h-12 rounded-lg"
                                                />
                                            ))}
                                        </div>
                                    ) : membersError ? (
                                        <p className="px-2 text-xs text-destructive">
                                            Could not load group members.
                                        </p>
                                    ) : (
                                        <div className="space-y-1">
                                            {members.map(member => (
                                                <div
                                                    key={member.userId}
                                                    className="flex items-center gap-2.5 rounded-lg px-2 py-2 transition-colors hover:bg-muted"
                                                >
                                                    <Avatar className="size-9 shrink-0">
                                                        <AvatarFallback className="bg-primary/10 text-xs font-medium text-primary">
                                                            {getInitials(member.username)}
                                                        </AvatarFallback>
                                                    </Avatar>

                                                    <div className="min-w-0 flex-1">
                                                        <p className="truncate text-sm font-medium">
                                                            {member.username}
                                                        </p>

                                                        <p
                                                            className={`text-xs ${
                                                                member.role === "OWNER"
                                                                    ? "text-primary"
                                                                    : "text-muted-foreground"
                                                            }`}
                                                        >
                                                            {member.role === "OWNER"
                                                                ? "Group owner"
                                                                : "Member"}
                                                        </p>
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            </aside>
                        </>
                    )}
                </>
            )}

            {/* Existing LiveKit call-room dialog */}

            {selectedGroup && (
                <Dialog
                    open={callRoomsOpen}
                    onOpenChange={handleCallRoomsOpenChange}
                >
                    <DialogContent className="flex h-[85vh] w-[95vw] max-w-3xl flex-col gap-0 overflow-hidden p-0">
                        <DialogHeader className="sr-only">
                            <DialogTitle>
                                {selectedGroup.name} call rooms
                            </DialogTitle>
                        </DialogHeader>

                        <div className="flex min-h-0 flex-1 flex-col">
                            {callError && (
                                <div className="shrink-0 border-b bg-destructive/10 px-4 py-3 text-sm text-destructive">
                                    {callError}
                                </div>
                            )}

                            <div className="min-h-0 flex-1">
                                <CallRoomsPanel
                                    groupId={selectedGroup.id}
                                    onJoinRoom={handleJoinCallRoom}
                                />
                            </div>
                        </div>
                    </DialogContent>
                </Dialog>
            )}
        </div>
    )
}
