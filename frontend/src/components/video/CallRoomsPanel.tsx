import {
    Loader2,
    Plus,
    RefreshCw,
    Users,
    Video,
} from "lucide-react"

import {
    useEffect,
    useState,
} from "react"

import type { FormEvent } from "react"

import { getApiErrorMessage } from "@/api/error"
import { videoApi } from "@/api/videoApi"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"

import {
    Avatar,
    AvatarFallback,
} from "@/components/ui/avatar"

import {
    Card,
    CardContent,
} from "@/components/ui/card"

import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog"

import type { CallRoom } from "@/types/callRoom"

interface CallRoomsPanelProps {
    groupId: string
    onJoinRoom: (callRoom: CallRoom) => void
}

interface CallRoomState {
    groupId: string | null
    items: CallRoom[]
}

function getInitials(name: string) {
    const words =
        name.trim().split(/\s+/).filter(Boolean)

    if (words.length === 0) {
        return "?"
    }

    if (words.length === 1) {
        return words[0].slice(0, 2).toUpperCase()
    }

    return (
        words[0][0]
        + words[words.length - 1][0]
    ).toUpperCase()
}

export default function CallRoomsPanel({
                                           groupId,
                                           onJoinRoom,
                                       }: CallRoomsPanelProps) {
    const [roomsState, setRoomsState] =
        useState<CallRoomState>({
            groupId: null,
            items: [],
        })

    const [createOpen, setCreateOpen] =
        useState(false)

    const [roomName, setRoomName] =
        useState("")

    const [creating, setCreating] =
        useState(false)

    const [refreshing, setRefreshing] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const rooms =
        roomsState.groupId === groupId
            ? roomsState.items
            : []

    const loading =
        roomsState.groupId !== groupId

    useEffect(() => {
        let cancelled = false

        async function loadRooms() {
            try {
                const response =
                    await videoApi.getCallRooms(groupId)

                if (cancelled) {
                    return
                }

                setRoomsState({
                    groupId,
                    items: response,
                })

                setError(null)

            } catch (error) {
                if (cancelled) {
                    return
                }

                setRoomsState({
                    groupId,
                    items: [],
                })

                setError(
                    getApiErrorMessage(
                        error,
                        "Could not load call rooms.",
                    ),
                )
            }
        }

        void loadRooms()

        const intervalId =
            window.setInterval(
                () => void loadRooms(),
                5000,
            )

        return () => {
            cancelled = true
            window.clearInterval(intervalId)
        }
    }, [groupId])

    async function refreshRooms() {
        try {
            setRefreshing(true)

            const response =
                await videoApi.getCallRooms(groupId)

            setRoomsState({
                groupId,
                items: response,
            })

            setError(null)

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not refresh call rooms.",
                ),
            )

        } finally {
            setRefreshing(false)
        }
    }

    async function handleCreateRoom(
        event: FormEvent<HTMLFormElement>,
    ) {
        event.preventDefault()

        const normalizedName =
            roomName.trim()

        if (!normalizedName || creating) {
            return
        }

        try {
            setCreating(true)
            setError(null)

            await videoApi.createCallRoom(
                groupId,
                {
                    name: normalizedName,
                },
            )

            const response =
                await videoApi.getCallRooms(groupId)

            setRoomsState({
                groupId,
                items: response,
            })

            setRoomName("")
            setCreateOpen(false)

        } catch (error) {
            setError(
                getApiErrorMessage(
                    error,
                    "Could not create the call room.",
                ),
            )

        } finally {
            setCreating(false)
        }
    }

    const occupiedRoomCount =
        rooms.filter(
            room => room.participants.length > 0,
        ).length

    return (
        <>
            <div className="flex h-full min-h-0 flex-col bg-background">

                {/* Header */}

                <div className="shrink-0 border-b bg-card px-4 py-4 sm:px-5">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex items-center gap-3">
                            <div className="icon-tile icon-tile-primary">
                                <Video className="size-5" />
                            </div>

                            <div>
                                <h2 className="text-base font-semibold">
                                    Call rooms
                                </h2>

                                <p className="mt-0.5 text-xs text-muted-foreground">
                                    Join a study session or create a room.
                                </p>
                            </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-2 pr-6">
                            <Button
                                size="icon"
                                variant="ghost"
                                aria-label="Refresh call rooms"
                                title="Refresh call rooms"
                                disabled={refreshing}
                                onClick={() => void refreshRooms()}
                            >
                                <RefreshCw
                                    className={
                                        refreshing
                                            ? "animate-spin motion-reduce:animate-none"
                                            : ""
                                    }
                                />
                            </Button>

                            <Button
                                size="sm"
                                onClick={() => setCreateOpen(true)}
                            >
                                <Plus />
                                Create
                            </Button>
                        </div>
                    </div>

                    {!loading && !error && (
                        <div className="mt-4 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                            <span>
                                {rooms.length}{" "}
                                {rooms.length === 1
                                    ? "room"
                                    : "rooms"}
                            </span>

                            <span aria-hidden="true">·</span>

                            <span className="flex items-center gap-1.5">
                                <span className="size-1.5 rounded-full bg-success" />

                                {occupiedRoomCount} with participants
                            </span>
                        </div>
                    )}
                </div>

                {/* Rooms */}

                <div className="min-h-0 flex-1 overflow-y-auto p-3 sm:p-5">

                    {loading ? (
                        <div className="space-y-3">
                            {[0, 1, 2].map(index => (
                                <Skeleton
                                    key={index}
                                    className="h-24 w-full rounded-xl"
                                />
                            ))}
                        </div>
                    ) : error && rooms.length === 0 ? (
                        <div
                            role="alert"
                            className="space-y-3 rounded-xl border border-destructive/25 bg-destructive/5 p-4"
                        >
                            <p className="text-sm text-destructive">
                                {error}
                            </p>

                            <Button
                                size="sm"
                                variant="outline"
                                disabled={refreshing}
                                onClick={() => void refreshRooms()}
                            >
                                Try again
                            </Button>
                        </div>
                    ) : rooms.length === 0 ? (
                        <div className="flex min-h-64 flex-col items-center justify-center gap-4 rounded-xl border border-dashed bg-card p-6 text-center">
                            <div className="icon-tile icon-tile-primary size-14 rounded-xl">
                                <Video className="size-6" />
                            </div>

                            <div>
                                <h3 className="font-semibold">
                                    No call rooms yet
                                </h3>

                                <p className="mt-2 max-w-xs text-sm leading-relaxed text-muted-foreground">
                                    Create a room for a study session,
                                    discussion or group call.
                                </p>
                            </div>

                            <Button
                                onClick={() => setCreateOpen(true)}
                            >
                                <Plus />
                                Create call room
                            </Button>
                        </div>
                    ) : (
                        <div className="space-y-3">

                            {error && (
                                <p
                                    role="alert"
                                    className="text-xs text-destructive"
                                >
                                    {error}
                                </p>
                            )}

                            {rooms.map(room => {
                                const occupied =
                                    room.participants.length > 0

                                return (
                                    <Card
                                        key={room.id}
                                        className={`
                                            gap-0 py-0
                                            transition-colors
                                            ${occupied
                                            ? "border-success/25"
                                            : ""}
                                        `}
                                    >
                                        <CardContent className="p-4">
                                            <div className="flex items-center gap-3">
                                                <div
                                                    className={`icon-tile ${
                                                        occupied
                                                            ? "icon-tile-success"
                                                            : "icon-tile-primary"
                                                    }`}
                                                >
                                                    <Video className="size-5" />
                                                </div>

                                                <div className="min-w-0 flex-1">
                                                    <h3 className="truncate text-sm font-semibold">
                                                        {room.name}
                                                    </h3>

                                                    <div
                                                        className={`mt-1 flex items-center gap-1.5 text-xs ${
                                                            occupied
                                                                ? "text-success"
                                                                : "text-muted-foreground"
                                                        }`}
                                                    >
                                                        <Users className="size-3" />

                                                        {room.participants.length}{" "}

                                                        {room.participants.length === 1
                                                            ? "participant"
                                                            : "participants"}
                                                    </div>
                                                </div>

                                                <Button
                                                    size="sm"
                                                    variant={
                                                        occupied
                                                            ? "default"
                                                            : "outline"
                                                    }
                                                    onClick={() => onJoinRoom(room)}
                                                    className="shrink-0"
                                                >
                                                    <Video />
                                                    Join
                                                </Button>
                                            </div>

                                            {occupied ? (
                                                <div className="mt-4 space-y-1 border-t pt-3">
                                                    {room.participants.map(participant => (
                                                        <div
                                                            key={participant.sid}
                                                            className="flex items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-muted"
                                                        >
                                                            <Avatar className="size-7">
                                                                <AvatarFallback className="bg-primary/10 text-[10px] font-semibold text-primary">
                                                                    {getInitials(participant.name)}
                                                                </AvatarFallback>
                                                            </Avatar>

                                                            <span className="min-w-0 flex-1 truncate text-sm">
                                                                {participant.name}
                                                            </span>

                                                            <span
                                                                className="size-1.5 shrink-0 rounded-full bg-success"
                                                                title="In this call"
                                                            />
                                                        </div>
                                                    ))}
                                                </div>
                                            ) : (
                                                <p className="mt-3 text-xs text-muted-foreground">
                                                    No participants reported.
                                                </p>
                                            )}
                                        </CardContent>
                                    </Card>
                                )
                            })}
                        </div>
                    )}
                </div>
            </div>

            {/* Create room */}

            <Dialog
                open={createOpen}
                onOpenChange={setCreateOpen}
            >
                <DialogContent>
                    <form onSubmit={handleCreateRoom}>
                        <DialogHeader>
                            <DialogTitle>
                                Create call room
                            </DialogTitle>

                            <DialogDescription>
                                Create a separate call inside this
                                Study Room.
                            </DialogDescription>
                        </DialogHeader>

                        <div className="space-y-2 py-5">
                            <label
                                htmlFor="call-room-name"
                                className="text-sm font-medium"
                            >
                                Room name
                            </label>

                            <Input
                                id="call-room-name"
                                autoFocus
                                maxLength={100}
                                placeholder="e.g. Algorithms discussion"
                                value={roomName}
                                disabled={creating}
                                onChange={event =>
                                    setRoomName(event.target.value)
                                }
                            />

                            <p className="text-xs text-muted-foreground">
                                {roomName.length}/100 characters
                            </p>
                        </div>

                        {error && (
                            <p className="mb-4 text-xs text-destructive">
                                {error}
                            </p>
                        )}

                        <DialogFooter>
                            <Button
                                type="button"
                                variant="outline"
                                disabled={creating}
                                onClick={() => setCreateOpen(false)}
                            >
                                Cancel
                            </Button>

                            <Button
                                type="submit"
                                disabled={
                                    creating || !roomName.trim()
                                }
                            >
                                {creating ? (
                                    <>
                                        <Loader2 className="animate-spin motion-reduce:animate-none" />
                                        Creating...
                                    </>
                                ) : (
                                    <>
                                        <Plus />
                                        Create room
                                    </>
                                )}
                            </Button>
                        </DialogFooter>
                    </form>
                </DialogContent>
            </Dialog>
        </>
    )
}
