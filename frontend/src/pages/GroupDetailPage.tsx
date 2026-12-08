import axios from "axios"

import {
    ArrowLeft,
    Check,
    Clock3,
    DoorOpen,
    Globe2,
    Lock,
    Trash2,
    UserMinus,
    UserPlus,
    Users,
    X,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import {
    Link,
    useNavigate,
    useParams,
} from "react-router-dom"

import { getApiErrorMessage } from "@/api/error"

import {
    approveJoinRequest,
    deleteGroup,
    getGroupById,
    getGroupMembers,
    getMyJoinRequest,
    getPendingJoinRequests,
    joinGroup,
    leaveGroup,
    rejectJoinRequest,
} from "@/api/groups"

import { useAuth } from "@/auth/useAuth"

import GroupIdentity from "@/components/groups/GroupIdentity"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"

import {
    Avatar,
    AvatarFallback,
} from "@/components/ui/avatar"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import type {
    GroupMember,
    StudyGroup,
} from "@/types/group"

import type {
    GroupJoinRequest,
} from "@/types/groupJoinRequest"

export default function GroupDetailPage() {
    const { groupId } = useParams()
    const navigate = useNavigate()
    const { user } = useAuth()

    const [group, setGroup] =
        useState<StudyGroup | null>(null)

    const [members, setMembers] =
        useState<GroupMember[]>([])

    const [myJoinRequest, setMyJoinRequest] =
        useState<GroupJoinRequest | null>(null)

    const [pendingRequests, setPendingRequests] =
        useState<GroupJoinRequest[]>([])

    const [loading, setLoading] =
        useState(Boolean(groupId))

    const [actionLoading, setActionLoading] =
        useState(false)

    const [requestActionId, setRequestActionId] =
        useState<string | null>(null)

    const [error, setError] =
        useState<string | null>(null)

    const [loadFailed, setLoadFailed] =
        useState(false)

    const [refreshKey, setRefreshKey] =
        useState(0)

    useEffect(() => {
        if (!groupId) return

        const currentGroupId = groupId

        let cancelled = false

        async function loadGroup() {
            try {
                setLoading(true)
                setError(null)
                setLoadFailed(false)

                setGroup(null)
                setMembers([])
                setMyJoinRequest(null)
                setPendingRequests([])

                const groupResponse =
                    await getGroupById(currentGroupId)

                if (cancelled) return

                setGroup(groupResponse)

                let hasPrivateContentAccess = true

                try {
                    const membersResponse =
                        await getGroupMembers(
                            currentGroupId,
                        )

                    if (cancelled) return

                    setMembers(membersResponse)

                } catch (error) {
                    const isPrivateAccessDenied =
                        groupResponse.visibility === "PRIVATE"
                        && axios.isAxiosError(error)
                        && error.response?.status === 403

                    if (isPrivateAccessDenied) {
                        hasPrivateContentAccess = false

                        if (!cancelled) {
                            setMembers([])
                        }
                    } else {
                        throw error
                    }
                }

                if (cancelled) return

                if (
                    groupResponse.visibility === "PRIVATE"
                    && !hasPrivateContentAccess
                ) {
                    const joinRequest =
                        await getMyJoinRequest(
                            currentGroupId,
                        )

                    if (!cancelled) {
                        setMyJoinRequest(joinRequest)
                    }
                }

                if (
                    groupResponse.visibility === "PRIVATE"
                    && groupResponse.ownerId === user?.id
                    && !cancelled
                ) {
                    const requests =
                        await getPendingJoinRequests(
                            currentGroupId,
                        )

                    if (!cancelled) {
                        setPendingRequests(requests)
                    }
                }

            } catch (error) {
                if (cancelled) return

                setLoadFailed(true)

                if (
                    axios.isAxiosError(error)
                    && error.response?.status === 404
                ) {
                    setError("Study group not found.")
                } else {
                    setError(
                        getApiErrorMessage(
                            error,
                            "Could not load this study group.",
                        ),
                    )
                }
            } finally {
                if (!cancelled) {
                    setLoading(false)
                }
            }
        }

        void loadGroup()

        return () => {
            cancelled = true
        }
    }, [
        groupId,
        refreshKey,
        user?.id,
    ])

    const isOwner =
        Boolean(group && user && group.ownerId === user.id)

    const isMember =
        members.some(member =>
            member.userId === user?.id,
        )

    const busy =
        actionLoading || requestActionId !== null

    function refreshGroup() {
        setRefreshKey(current => current + 1)
    }

    async function handleJoin() {
        if (!groupId || busy) return

        try {
            setActionLoading(true)
            setError(null)

            await joinGroup(groupId)

            refreshGroup()

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    group?.visibility === "PRIVATE"
                        ? "Could not send the join request."
                        : "Could not join this study group.",
                ),
            )
        } finally {
            setActionLoading(false)
        }
    }

    async function handleLeave() {
        if (!groupId || !group || busy) return

        try {
            setActionLoading(true)
            setError(null)

            await leaveGroup(groupId)

            refreshGroup()

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not leave this study group.",
                ),
            )
        } finally {
            setActionLoading(false)
        }
    }

    async function handleDelete() {
        if (!groupId || busy) return

        const confirmed = window.confirm(
            "Are you sure you want to delete this study group?",
        )

        if (!confirmed) return

        try {
            setActionLoading(true)
            setError(null)

            await deleteGroup(groupId)

            navigate("/groups")

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not delete this study group.",
                ),
            )
        } finally {
            setActionLoading(false)
        }
    }

    async function handleApprove(requestId: string) {
        if (!groupId || busy) return

        try {
            setRequestActionId(requestId)
            setError(null)

            await approveJoinRequest(
                groupId,
                requestId,
            )

            refreshGroup()

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not approve this join request.",
                ),
            )
        } finally {
            setRequestActionId(null)
        }
    }

    async function handleReject(requestId: string) {
        if (!groupId || busy) return

        try {
            setRequestActionId(requestId)
            setError(null)

            await rejectJoinRequest(
                groupId,
                requestId,
            )

            refreshGroup()

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not reject this join request.",
                ),
            )
        } finally {
            setRequestActionId(null)
        }
    }

    function renderPrimaryAction() {
        if (!group || loadFailed) {
            return null
        }

        if (isMember) {
            return (
                <Button
                    render={
                        <Link to={`/rooms/${group.id}`} />
                    }
                >
                    <DoorOpen />
                    Open study room
                </Button>
            )
        }

        if (group.visibility === "PUBLIC") {
            return (
                <Button
                    disabled={busy}
                    onClick={() => void handleJoin()}
                >
                    <UserPlus />

                    {actionLoading
                        ? "Joining..."
                        : "Join group"}
                </Button>
            )
        }

        if (myJoinRequest?.status === "PENDING") {
            return (
                <Button disabled variant="outline">
                    <Clock3 />
                    Request pending
                </Button>
            )
        }

        return (
            <Button
                disabled={busy}
                onClick={() => void handleJoin()}
            >
                <UserPlus />

                {actionLoading
                    ? "Sending..."
                    : myJoinRequest
                        ? "Request again"
                        : "Request to join"}
            </Button>
        )
    }

    if (loading) {
        return (
            <div className="space-y-4">
                <Skeleton className="h-9 w-32" />
                <Skeleton className="h-60 rounded-xl" />
                <Skeleton className="h-72 rounded-xl" />
            </div>
        )
    }

    if (!group) {
        return (
            <Card>
                <CardHeader>
                    <CardTitle>
                        Study group unavailable
                    </CardTitle>

                    <CardDescription>
                        {error || "Study group not found."}
                    </CardDescription>
                </CardHeader>

                <CardContent className="flex flex-wrap gap-2">
                    <Button
                        variant="outline"
                        render={<Link to="/groups" />}
                    >
                        <ArrowLeft />
                        Back to groups
                    </Button>

                    {groupId && (
                        <Button onClick={refreshGroup}>
                            Try again
                        </Button>
                    )}
                </CardContent>
            </Card>
        )
    }

    const canSeeMembers =
        !loadFailed
        && (
            group.visibility === "PUBLIC"
            || isMember
        )

    return (
        <div className="section-enter space-y-6">

            <Button
                variant="ghost"
                className="text-muted-foreground"
                render={<Link to="/groups" />}
            >
                <ArrowLeft />
                Back to groups
            </Button>

            {/* Group identity */}

            <Card className="gap-0 overflow-hidden py-0">
                <div
                    aria-hidden="true"
                    className="h-20 border-b bg-primary/10 sm:h-28"
                />

                <CardContent className="px-5 pb-6 sm:px-7">
                    <div className="-mt-6 w-fit rounded-xl border-4 border-card bg-card">
                        <GroupIdentity
                            id={group.id}
                            name={group.name}
                            size="lg"
                        />
                    </div>

                    <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
                        <div className="min-w-0 flex-1">
                            <h1 className="break-words text-2xl font-semibold tracking-tight">
                                {group.name}
                            </h1>

                            <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                                {group.visibility === "PRIVATE" ? (
                                    <span className="inline-flex items-center gap-1.5 rounded-md bg-muted px-2 py-1">
                                        <Lock className="size-3" />
                                        Private group
                                    </span>
                                ) : (
                                    <span className="inline-flex items-center gap-1.5 rounded-md bg-success/10 px-2 py-1 text-success">
                                        <Globe2 className="size-3" />
                                        Public group
                                    </span>
                                )}

                                {canSeeMembers && (
                                    <span className="inline-flex items-center gap-1.5">
                                        <Users className="size-3.5" />

                                        {members.length}{" "}

                                        {members.length === 1
                                            ? "member"
                                            : "members"}
                                    </span>
                                )}
                            </div>

                            <p className="mt-4 max-w-2xl whitespace-pre-wrap break-words text-sm leading-relaxed text-muted-foreground">
                                {group.description
                                    || "No description provided."}
                            </p>

                            <p className="mt-3 text-xs text-muted-foreground">
                                Created by{" "}

                                <span className="font-medium text-foreground">
                                    {group.ownerUsername}
                                </span>
                            </p>
                        </div>

                        {!loadFailed && (
                            <div className="flex flex-wrap gap-2">
                                {renderPrimaryAction()}

                                {isMember && !isOwner && (
                                    <Button
                                        variant="outline"
                                        disabled={busy}
                                        onClick={() =>
                                            void handleLeave()
                                        }
                                    >
                                        <UserMinus />
                                        Leave group
                                    </Button>
                                )}

                                {isOwner && (
                                    <Button
                                        variant="destructive"
                                        disabled={busy}
                                        onClick={() =>
                                            void handleDelete()
                                        }
                                    >
                                        <Trash2 />
                                        Delete group
                                    </Button>
                                )}
                            </div>
                        )}
                    </div>
                </CardContent>
            </Card>

            {error && (
                <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/25 bg-destructive/5 p-3 text-sm text-destructive"
                >
                    <p>{error}</p>

                    {loadFailed && (
                        <Button
                            variant="outline"
                            size="sm"
                            onClick={refreshGroup}
                        >
                            Try again
                        </Button>
                    )}
                </div>
            )}

            {/* Private group access */}

            {!loadFailed
                && group.visibility === "PRIVATE"
                && !isMember
                && !isOwner && (
                    <Card>
                        <CardContent className="flex items-start gap-4">
                            <div className="icon-tile icon-tile-primary">
                                <Lock className="size-5" />
                            </div>

                            <div className="min-w-0 space-y-2">
                                <h2 className="font-semibold">
                                    Private group
                                </h2>

                                <p className="text-sm text-muted-foreground">
                                    Request access to join this group's
                                    study room and view its members.
                                </p>

                                {myJoinRequest && (
                                    <div className="inline-flex items-center gap-2 rounded-md bg-muted px-2.5 py-1.5 text-xs">
                                        <Clock3 className="size-3.5 text-muted-foreground" />

                                        Request status:{" "}

                                        <span className="font-medium">
                                            {myJoinRequest.status}
                                        </span>
                                    </div>
                                )}
                            </div>
                        </CardContent>
                    </Card>
                )}

            {/* Owner approval queue */}

            {!loadFailed
                && isOwner
                && group.visibility === "PRIVATE" && (
                    <Card>
                        <CardHeader>
                            <div className="flex items-center gap-3">
                                <div className="icon-tile icon-tile-primary">
                                    <UserPlus className="size-5" />
                                </div>

                                <div>
                                    <CardTitle>
                                        Join requests
                                    </CardTitle>

                                    <CardDescription className="mt-1">
                                        {pendingRequests.length} pending requests
                                    </CardDescription>
                                </div>
                            </div>
                        </CardHeader>

                        <CardContent>
                            {pendingRequests.length === 0 ? (
                                <p className="py-5 text-center text-sm text-muted-foreground">
                                    No pending join requests.
                                </p>
                            ) : (
                                <div className="divide-y">
                                    {pendingRequests.map(request => (
                                        <div
                                            key={request.id}
                                            className="flex flex-wrap items-center justify-between gap-3 py-3"
                                        >
                                            <div className="flex min-w-0 flex-1 items-center gap-3">
                                                <Avatar className="size-10 shrink-0">
                                                    <AvatarFallback className="bg-accent font-semibold text-accent-foreground">
                                                        {request.username
                                                            .slice(0, 2)
                                                            .toUpperCase()}
                                                    </AvatarFallback>
                                                </Avatar>

                                                <div className="min-w-0">
                                                    <p className="truncate text-sm font-medium">
                                                        {request.username}
                                                    </p>

                                                    <p className="mt-1 text-xs text-muted-foreground">
                                                        Pending approval
                                                    </p>
                                                </div>
                                            </div>

                                            <div className="flex shrink-0 gap-2">
                                                <Button
                                                    size="sm"
                                                    disabled={busy}
                                                    onClick={() =>
                                                        void handleApprove(
                                                            request.id,
                                                        )
                                                    }
                                                >
                                                    <Check />
                                                    Approve
                                                </Button>

                                                <Button
                                                    size="sm"
                                                    variant="outline"
                                                    disabled={busy}
                                                    onClick={() =>
                                                        void handleReject(
                                                            request.id,
                                                        )
                                                    }
                                                >
                                                    <X />
                                                    Reject
                                                </Button>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            )}
                        </CardContent>
                    </Card>
                )}

            {/* Member list */}

            {canSeeMembers && (
                <Card>
                    <CardHeader>
                        <div className="flex items-center gap-3">
                            <div className="icon-tile icon-tile-info">
                                <Users className="size-5" />
                            </div>

                            <div>
                                <CardTitle>
                                    Members
                                </CardTitle>

                                <CardDescription className="mt-1">
                                    {members.length}{" "}

                                    {members.length === 1
                                        ? "member"
                                        : "members"}
                                </CardDescription>
                            </div>
                        </div>
                    </CardHeader>

                    <CardContent>
                        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                            {members.map(member => (
                                <div
                                    key={member.userId}
                                    className="flex min-w-0 items-center gap-3 rounded-lg border p-3 transition-colors hover:bg-muted/40"
                                >
                                    <Avatar className="size-10 shrink-0">
                                        <AvatarFallback className="bg-primary/10 text-xs font-semibold text-primary">
                                            {member.username
                                                .slice(0, 2)
                                                .toUpperCase()}
                                        </AvatarFallback>
                                    </Avatar>

                                    <div className="min-w-0 flex-1">
                                        <p className="truncate text-sm font-medium">
                                            {member.username}
                                        </p>

                                        <p
                                            className={`mt-0.5 text-xs ${
                                                member.role === "OWNER"
                                                    ? "font-medium text-primary"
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
                    </CardContent>
                </Card>
            )}
        </div>
    )
}
