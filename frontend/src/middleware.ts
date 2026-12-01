import { NextResponse, type NextRequest } from "next/server";

// UX-only gate: bounce visitors with no session hint to /login. Real authentication and
// RBAC are enforced by the FastAPI backend on every request. The CSRF cookie (Path=/,
// same lifetime as the refresh token) is used as the hint because the refresh cookie is
// scoped to /api/auth and the access cookie is short-lived.
const PROTECTED = ["/receiver", "/sender", "/review", "/discover"];

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (!PROTECTED.some((p) => pathname === p || pathname.startsWith(p + "/"))) return NextResponse.next();
  const hasSession = ["__Host-rc_at", "rc_at", "__Host-rc_csrf", "rc_csrf"].some((n) => req.cookies.has(n));
  if (hasSession) return NextResponse.next();
  const url = req.nextUrl.clone();
  url.pathname = "/login";
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url);
}

export const config = { matcher: ["/receiver/:path*", "/sender/:path*", "/review/:path*", "/discover/:path*"] };
