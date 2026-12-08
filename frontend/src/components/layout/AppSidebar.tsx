import {
    ChevronsUpDown,
    LogOut,
    UserRound,
} from "lucide-react"

import {
    NavLink,
    useLocation,
    useNavigate,
} from "react-router-dom"

import { useAuth } from "@/auth/useAuth"

import { mainNavigation } from "@/config/navigation"

import {
    Avatar,
    AvatarFallback,
} from "@/components/ui/avatar"

import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuGroup,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

import {
    Sidebar,
    SidebarContent,
    SidebarHeader,
    SidebarFooter,
    SidebarGroup,
    SidebarGroupContent,
    SidebarGroupLabel,
    SidebarMenu,
    SidebarMenuButton,
    SidebarMenuItem,
    SidebarRail,
} from "@/components/ui/sidebar"

const navigationSections = [
    {
        title: "Workspace",

        paths: [
            "/",
            "/groups",
            "/rooms",
        ],
    },
    {
        title: "Community",

        paths: [
            "/friends",
            "/messages",
        ],
    },
    {
        title: "Learning",

        paths: [
            "/challenges",
        ],
    },
]

const logoUrl =
    `${import.meta.env.BASE_URL}group-study-logo.png`

export default function AppSidebar() {

    const location = useLocation()

    const navigate = useNavigate()

    const { user, logout } = useAuth()

    const initials =
        user?.username
            ?.slice(0, 2)
            .toUpperCase() ?? "US"

    function handleProfile() {

        navigate("/profile")
    }

    function handleLogout() {

        logout()

        navigate("/login", {
            replace: true,
        })
    }

    function isActive(path: string) {

        if (path === "/") {

            return location.pathname === "/"
        }

        return (
            location.pathname === path

            || location.pathname.startsWith(
                `${path}/`,
            )
        )
    }

    return (

        <Sidebar
            collapsible="icon"
            className="border-sidebar-border"
        >

            {/* Application branding */}

            <SidebarHeader className="
                border-b border-sidebar-border
                px-3 py-3
                group-data-[collapsible=icon]:px-2
            ">

                <SidebarMenu>

                    <SidebarMenuItem>

                        <SidebarMenuButton
                            size="lg"
                            tooltip="Group Study"
                            render={
                                <NavLink to="/" end />
                            }
                            className="
                                h-11 gap-2.5 px-1
                                hover:bg-sidebar-accent/60
                            "
                        >

                            <img
                                src={logoUrl}
                                alt="Group Study logo"
                                width={36}
                                height={36}
                                className="
                                    size-9 shrink-0
                                    object-contain
                                    group-data-[collapsible=icon]:size-8
                                "
                            />

                            <div className="
                                grid min-w-0 flex-1
                                text-left leading-tight
                                group-data-[collapsible=icon]:hidden
                            ">

                                <span className="
                                    truncate text-base
                                    font-semibold tracking-tight
                                    text-foreground
                                ">

                                    Group Study

                                </span>

                                <span className="
                                    mt-0.5 truncate
                                    text-xs
                                    text-muted-foreground
                                ">

                                    Workspace

                                </span>

                            </div>

                        </SidebarMenuButton>

                    </SidebarMenuItem>

                </SidebarMenu>

            </SidebarHeader>

            {/* Navigation */}

            <SidebarContent className="
                gap-3 px-1 py-3
                group-data-[collapsible=icon]:px-0
            ">

                {navigationSections.map(section => (

                    <SidebarGroup
                        key={section.title}
                        className="py-0"
                    >

                        <SidebarGroupLabel className="
                            mb-1 px-3 text-[11px]
                            font-semibold uppercase
                            tracking-wider
                            text-muted-foreground
                        ">

                            {section.title}

                        </SidebarGroupLabel>

                        <SidebarGroupContent>

                            <SidebarMenu className="gap-1">

                                {section.paths.map(path => {

                                    const item =
                                        mainNavigation.find(
                                            entry =>
                                                entry.path === path,
                                        )

                                    if (!item) {

                                        return null
                                    }

                                    return (

                                        <SidebarMenuItem
                                            key={item.path}
                                        >

                                            <SidebarMenuButton
                                                isActive={
                                                    isActive(item.path)
                                                }
                                                tooltip={item.title}
                                                render={
                                                    <NavLink
                                                        to={item.path}
                                                        end={
                                                            item.path === "/"
                                                        }
                                                    />
                                                }
                                                className="
                                                    h-9 gap-3
                                                    rounded-lg px-3
                                                    font-medium
                                                "
                                            >

                                                <item.icon className="
                                                    size-[17px]
                                                " />

                                                <span>

                                                    {item.title}

                                                </span>

                                            </SidebarMenuButton>

                                        </SidebarMenuItem>

                                    )
                                })}

                            </SidebarMenu>

                        </SidebarGroupContent>

                    </SidebarGroup>

                ))}

            </SidebarContent>

            {/* Account */}

            <SidebarFooter className="
                border-t border-sidebar-border
                p-2
            ">

                <SidebarMenu>

                    <SidebarMenuItem>

                        <DropdownMenu>

                            <DropdownMenuTrigger
                                className="
                                    flex h-12 w-full
                                    items-center gap-2.5
                                    overflow-hidden
                                    rounded-lg p-2
                                    text-left text-sm
                                    outline-none
                                    transition-colors
                                    duration-150
                                    hover:bg-sidebar-accent
                                    hover:text-sidebar-accent-foreground
                                    focus-visible:ring-2
                                    focus-visible:ring-sidebar-ring
                                    data-popup-open:bg-sidebar-accent
                                    group-data-[collapsible=icon]:size-8
                                    group-data-[collapsible=icon]:p-0
                                "
                                title={
                                    user?.username
                                    ?? "My account"
                                }
                            >

                                <Avatar className="
                                    size-8 shrink-0
                                ">

                                    <AvatarFallback className="
                                        bg-primary/10
                                        text-xs
                                        font-semibold
                                        text-primary
                                    ">

                                        {initials}

                                    </AvatarFallback>

                                </Avatar>

                                <div className="
                                    grid min-w-0 flex-1
                                    text-left leading-tight
                                    group-data-[collapsible=icon]:hidden
                                ">

                                    <span className="
                                        truncate font-medium
                                        text-foreground
                                    ">

                                        {user?.username
                                            ?? "User"}

                                    </span>

                                    <span className="
                                        mt-0.5 truncate
                                        text-xs
                                        text-muted-foreground
                                    ">

                                        My account

                                    </span>

                                </div>

                                <ChevronsUpDown className="
                                    ml-auto size-4
                                    shrink-0
                                    text-muted-foreground
                                    group-data-[collapsible=icon]:hidden
                                " />

                            </DropdownMenuTrigger>

                            <DropdownMenuContent
                                side="top"
                                align="start"
                                sideOffset={8}
                                className="min-w-56"
                            >

                                <DropdownMenuGroup>

                                    <DropdownMenuLabel>

                                        <div className="
                                            flex items-center
                                            gap-2.5 py-1
                                        ">

                                            <Avatar className="size-9">

                                                <AvatarFallback className="
                                                    bg-primary/10
                                                    font-semibold
                                                    text-primary
                                                ">

                                                    {initials}

                                                </AvatarFallback>

                                            </Avatar>

                                            <div className="
                                                grid min-w-0
                                                text-sm leading-tight
                                            ">

                                                <span className="
                                                    truncate font-medium
                                                ">

                                                    {user?.username
                                                        ?? "User"}

                                                </span>

                                                <span className="
                                                    mt-0.5 text-xs
                                                    text-muted-foreground
                                                ">

                                                    My account

                                                </span>

                                            </div>

                                        </div>

                                    </DropdownMenuLabel>

                                </DropdownMenuGroup>

                                <DropdownMenuSeparator />

                                <DropdownMenuItem
                                    onClick={handleProfile}
                                >

                                    <UserRound />

                                    Profile

                                </DropdownMenuItem>

                                <DropdownMenuSeparator />

                                <DropdownMenuItem
                                    variant="destructive"
                                    onClick={handleLogout}
                                >

                                    <LogOut />

                                    Log out

                                </DropdownMenuItem>

                            </DropdownMenuContent>

                        </DropdownMenu>

                    </SidebarMenuItem>

                </SidebarMenu>

            </SidebarFooter>

            <SidebarRail />

        </Sidebar>

    )
}
