import type { Metadata, Viewport } from "next";
import { Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { Navigation } from "@/components/Navigation";
import { Footer } from "@/components/Footer";
import { AuthProvider } from "@/context/AuthContext";
import { PwaShellControls } from "@/components/PwaShellControls";
import { SiteExperienceChrome } from "@/components/SiteExperienceChrome";
import { OpeningCurtain } from "@/components/OpeningCurtain";

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700", "800"],
  variable: "--font-sans",
  display: "swap",
});

export const viewport: Viewport = {
  themeColor: "#14533C",
  width: "device-width",
  initialScale: 1,
};

export const metadata: Metadata = {
  title: "Rovana — Shared Urban Mobility",
  description:
    "Find travellers headed in the same direction, share a cab, and coordinate verified urban rides from booking to arrival.",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "Rovana",
  },
  icons: {
    icon: [
      { url: "/icons/brand-mark.png?v=3", sizes: "256x256", type: "image/png" },
      { url: "/favicon.ico?v=3", sizes: "any" },
      { url: "/icons/icon-192x192.png?v=3", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512x512.png?v=3", sizes: "512x512", type: "image/png" },
    ],
    shortcut: [{ url: "/favicon.ico?v=3" }],
    apple: [
      { url: "/icons/apple-touch-icon.png?v=3", sizes: "180x180", type: "image/png" },
    ],
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`h-full ${plusJakarta.variable}`} suppressHydrationWarning>
      <body className="min-h-full flex flex-col bg-[var(--bg-canvas)] text-[var(--text-primary)] selection:bg-[#14533C]/20 selection:text-[#111312] antialiased">
        <OpeningCurtain />
        <a href="#main-content" className="skip-to-content">
          Skip to main content
        </a>
        <AuthProvider>
          <Navigation />

          <div className="flex-1 lg:pt-[68px] flex flex-col min-h-screen">
            <SiteExperienceChrome>
              <main
                id="main-content"
                tabIndex={-1}
                className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-10 pt-8 pb-24 lg:pb-12 focus:outline-none"
              >
                {children}
              </main>
            </SiteExperienceChrome>
            <Footer />
          </div>

          <PwaShellControls />
        </AuthProvider>
      </body>
    </html>
  );
}
