import {
    Outlet,
    useLocation,
} from "react-router-dom"

import CallProvider from "@/call/CallProvider"

import GlobalCallOverlay from "@/call/GlobalCallOverlay"

import AppHeader from "@/components/layout/AppHeader"

import AppSidebar from "@/components/layout/AppSidebar"

import {
    SidebarInset,
    SidebarProvider,
} from "@/components/ui/sidebar"

export default function AppLayout() {

    const location = useLocation()

    const isStudyRooms =
        location.pathname === "/rooms"

        || location.pathname.startsWith(
            "/rooms/",
        )

    const isMessages =
        location.pathname === "/messages"

        || location.pathname.startsWith(
            "/messages/",
        )

    const isWorkspace =
        isStudyRooms || isMessages

    return (

        <CallProvider>

            <SidebarProvider>

                <AppSidebar />

                <SidebarInset
                    className={
                        isWorkspace

                            ? "h-svh min-w-0 overflow-hidden"

                            : "min-h-svh min-w-0"
                    }
                >

                    <AppHeader />

                    <div
                        className={
                            isWorkspace

                                ? `
                                    min-h-0 min-w-0
                                    flex-1 overflow-hidden
                                `

                                : `
                                    min-w-0 flex-1
                                    px-4 py-5
                                    sm:px-6 sm:py-6
                                    lg:px-8
                                `
                        }
                    >

                        {isWorkspace ? (

                            <Outlet />

                        ) : (

                            <div className="page-container">

                                <Outlet />

                            </div>

                        )}

                    </div>

                </SidebarInset>

                <GlobalCallOverlay />

            </SidebarProvider>

        </CallProvider>

    )
}
