import Sidebar from "@/components/layout/sidebar";
import Header from "@/components/layout/header";
import BottomNav from "@/components/layout/bottom-nav";

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex h-screen overflow-hidden bg-[#0a0e1a]">
      {/* 桌面端侧边栏（移动端隐藏） */}
      <Sidebar />

      <div className="flex flex-col flex-1 min-w-0">
        <Header />

        {/* 内容区：移动端底部留出 BottomNav 高度（56px + safe-area） */}
        <main className="flex-1 overflow-y-auto p-4 pb-20 md:pb-4">
          {children}
        </main>
      </div>

      {/* 移动端底部导航（桌面端隐藏） */}
      <BottomNav />
    </div>
  );
}
