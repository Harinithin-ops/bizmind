import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "BizMind AI · Business intelligence",
  description: "Analyze business performance, monitor data quality and explore forecasts from your company datasets.",
  icons: { icon: "/mark.svg" },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
