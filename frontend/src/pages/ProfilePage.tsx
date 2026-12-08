import {
    Camera,
    LoaderCircle,
    Pencil,
    Save,
    UserRound,
    X,
} from "lucide-react"

import {
    useEffect,
    useRef,
    useState,
    type ChangeEvent,
} from "react"

import {
    getMyProfile,
    resolveAvatarUrl,
    updateMyAvatar,
    updateMyProfile,
} from "@/api/profileApi"

import {
    Avatar,
    AvatarFallback,
    AvatarImage,
} from "@/components/ui/avatar"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card"

import type { UserProfile } from "@/types/profile"

function getInitials(name: string): string {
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

export default function ProfilePage() {
    const [profile, setProfile] =
        useState<UserProfile | null>(null)

    const [displayName, setDisplayName] =
        useState("")

    const [bio, setBio] =
        useState("")

    const [isEditing, setIsEditing] =
        useState(false)

    const [isLoading, setIsLoading] =
        useState(true)

    const [isSaving, setIsSaving] =
        useState(false)

    const [isUploadingAvatar, setIsUploadingAvatar] =
        useState(false)

    const [error, setError] =
        useState<string | null>(null)

    const [avatarRevision, setAvatarRevision] =
        useState(0)

    const [retryKey, setRetryKey] =
        useState(0)

    const fileInputRef =
        useRef<HTMLInputElement>(null)

    useEffect(() => {
        let cancelled = false

        async function loadProfile() {
            try {
                setIsLoading(true)
                setError(null)

                const data = await getMyProfile()

                if (cancelled) return

                setProfile(data)
                setDisplayName(data.displayName)
                setBio(data.bio ?? "")

            } catch {
                if (!cancelled) {
                    setError(
                        "Unable to load your profile.",
                    )
                }
            } finally {
                if (!cancelled) {
                    setIsLoading(false)
                }
            }
        }

        void loadProfile()

        return () => {
            cancelled = true
        }
    }, [retryKey])

    function cancelEditing() {
        if (!profile) return

        setDisplayName(profile.displayName)
        setBio(profile.bio ?? "")
        setError(null)
        setIsEditing(false)
    }

    async function saveProfile() {
        if (isSaving || isUploadingAvatar) return

        const normalizedDisplayName =
            displayName.trim()

        if (!normalizedDisplayName) {
            setError(
                "Display name must not be empty.",
            )

            return
        }

        try {
            setIsSaving(true)
            setError(null)

            const updated = await updateMyProfile({
                displayName: normalizedDisplayName,
                bio: bio.trim() || null,
            })

            setProfile(updated)
            setDisplayName(updated.displayName)
            setBio(updated.bio ?? "")
            setIsEditing(false)

        } catch {
            setError("Unable to update your profile.")

        } finally {
            setIsSaving(false)
        }
    }

    async function handleAvatarChange(
        event: ChangeEvent<HTMLInputElement>,
    ) {
        const file = event.target.files?.[0]

        if (!file) return

        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp",
        ]

        if (!allowedTypes.includes(file.type)) {
            setError(
                "Avatar must be a JPEG, PNG, or WebP image.",
            )

            event.target.value = ""
            return
        }

        if (file.size > 5 * 1024 * 1024) {
            setError("Avatar size must not exceed 5 MB.")

            event.target.value = ""
            return
        }

        try {
            setIsUploadingAvatar(true)
            setError(null)

            const updated = await updateMyAvatar(file)

            setProfile(updated)

            setAvatarRevision(
                current => current + 1,
            )

        } catch {
            setError("Unable to upload avatar.")

        } finally {
            setIsUploadingAvatar(false)
            event.target.value = ""
        }
    }

    const busy =
        isSaving || isUploadingAvatar

    const rawAvatarUrl =
        profile
            ? resolveAvatarUrl(profile.avatarUrl)
            : null

    const avatarUrl =
        rawAvatarUrl
            ? `${rawAvatarUrl}${
                rawAvatarUrl.includes("?") ? "&" : "?"
            }v=${avatarRevision}`
            : undefined

    return (
        <div className="section-enter mx-auto w-full max-w-4xl space-y-6">
            <section>
                <h1 className="page-heading">
                    Profile
                </h1>

                <p className="page-description">
                    Manage your public profile information.
                </p>
            </section>

            {isLoading ? (
                <div className="space-y-4">
                    <Skeleton className="h-60 rounded-xl" />
                    <Skeleton className="h-72 rounded-xl" />
                </div>
            ) : !profile ? (
                <Card>
                    <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
                        <div className="icon-tile icon-tile-primary size-14">
                            <UserRound className="size-6" />
                        </div>

                        <h2 className="font-semibold">
                            Profile unavailable
                        </h2>

                        <p className="text-sm text-muted-foreground">
                            {error ?? "Could not load your profile."}
                        </p>

                        <Button
                            variant="outline"
                            onClick={() =>
                                setRetryKey(value => value + 1)
                            }
                        >
                            Try again
                        </Button>
                    </CardContent>
                </Card>
            ) : (
                <>
                    <Card className="gap-0 overflow-hidden py-0">
                        <div
                            aria-hidden="true"
                            className="h-24 border-b bg-primary/12 sm:h-32"
                        />

                        <CardContent className="px-5 pb-6 sm:px-7">
                            <div className="flex flex-wrap items-end justify-between gap-4">
                                <div className="relative -mt-10 w-fit">
                                    <Avatar className="size-24 border-4 border-card">
                                        <AvatarImage
                                            src={avatarUrl}
                                            alt={profile.displayName}
                                        />

                                        <AvatarFallback className="bg-accent text-2xl font-semibold text-accent-foreground">
                                            {getInitials(
                                                profile.displayName,
                                            )}
                                        </AvatarFallback>
                                    </Avatar>

                                    <Button
                                        type="button"
                                        size="icon"
                                        className="absolute bottom-0 right-0 rounded-full border-2 border-card"
                                        disabled={busy}
                                        aria-label="Change avatar"
                                        title="Change avatar"
                                        onClick={() =>
                                            fileInputRef.current?.click()
                                        }
                                    >
                                        {isUploadingAvatar ? (
                                            <LoaderCircle className="animate-spin motion-reduce:animate-none" />
                                        ) : (
                                            <Camera />
                                        )}
                                    </Button>

                                    <input
                                        ref={fileInputRef}
                                        type="file"
                                        accept="image/jpeg,image/png,image/webp"
                                        className="hidden"
                                        onChange={handleAvatarChange}
                                    />
                                </div>

                                {!isEditing && (
                                    <Button
                                        variant="outline"
                                        disabled={busy}
                                        onClick={() =>
                                            setIsEditing(true)
                                        }
                                    >
                                        <Pencil />
                                        Edit profile
                                    </Button>
                                )}
                            </div>

                            <div className="mt-4 min-w-0">
                                <h2 className="break-words text-xl font-semibold tracking-tight">
                                    {profile.displayName}
                                </h2>

                                <p className="mt-1 text-sm text-muted-foreground">
                                    @{profile.username}
                                </p>

                                {profile.bio && (
                                    <p className="mt-4 whitespace-pre-wrap break-words text-sm leading-relaxed">
                                        {profile.bio}
                                    </p>
                                )}

                                <p className="mt-4 text-xs text-muted-foreground">
                                    Avatar: JPEG, PNG or WebP, maximum 5 MB.
                                </p>
                            </div>
                        </CardContent>
                    </Card>

                    {error && (
                        <div
                            role="alert"
                            className="rounded-lg border border-destructive/25 bg-destructive/5 p-3 text-sm text-destructive"
                        >
                            {error}
                        </div>
                    )}

                    <Card>
                        <CardHeader>
                            <CardTitle>
                                Personal information
                            </CardTitle>

                            <CardDescription>
                                This information can be seen by other users.
                            </CardDescription>
                        </CardHeader>

                        <CardContent className="space-y-6">
                            <div className="grid gap-5 sm:grid-cols-2">
                                <div className="space-y-2">
                                    <Label htmlFor="username">
                                        Username
                                    </Label>

                                    <Input
                                        id="username"
                                        value={profile.username}
                                        className="h-10"
                                        disabled
                                    />

                                    <p className="text-xs text-muted-foreground">
                                        Your username cannot be changed.
                                    </p>
                                </div>

                                <div className="space-y-2">
                                    <Label htmlFor="display-name">
                                        Display name
                                    </Label>

                                    <Input
                                        id="display-name"
                                        value={displayName}
                                        maxLength={100}
                                        disabled={!isEditing || busy}
                                        className="h-10"
                                        onChange={event =>
                                            setDisplayName(
                                                event.target.value,
                                            )
                                        }
                                    />
                                </div>
                            </div>

                            <div className="space-y-2">
                                <div className="flex items-center justify-between">
                                    <Label htmlFor="bio">
                                        Bio
                                    </Label>

                                    {isEditing && (
                                        <span className="text-xs tabular-nums text-muted-foreground">
                                            {bio.length}/500
                                        </span>
                                    )}
                                </div>

                                <Textarea
                                    id="bio"
                                    value={bio}
                                    maxLength={500}
                                    rows={5}
                                    disabled={!isEditing || busy}
                                    placeholder="Tell others a little about yourself..."
                                    onChange={event =>
                                        setBio(event.target.value)
                                    }
                                />
                            </div>

                            {isEditing && (
                                <div className="flex flex-wrap justify-end gap-2 border-t pt-5">
                                    <Button
                                        type="button"
                                        variant="outline"
                                        disabled={busy}
                                        onClick={cancelEditing}
                                    >
                                        <X />
                                        Cancel
                                    </Button>

                                    <Button
                                        type="button"
                                        disabled={
                                            busy
                                            || !displayName.trim()
                                        }
                                        onClick={() =>
                                            void saveProfile()
                                        }
                                    >
                                        {isSaving ? (
                                            <LoaderCircle className="animate-spin motion-reduce:animate-none" />
                                        ) : (
                                            <Save />
                                        )}

                                        Save changes
                                    </Button>
                                </div>
                            )}
                        </CardContent>
                    </Card>
                </>
            )}
        </div>
    )
}
