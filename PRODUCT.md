# EventMan — Product Truth

EventMan is a server-rendered event publishing, attendance coordination, and verified ticketing platform built for civic programmes, conferences, workshops, concerts, and community gatherings.

## Core User Roles & Capabilities

- **Visitors & Participants:** Discover published upcoming and past events, filter by keyword, category, and schedule window, view structured event details, toggle free RSVP registrations with optimistic UI feedback, settle paid admissions through SSLCommerz checkout, and track upcoming schedules and verified receipts on their personal dashboard.
- **Organizers:** Publish and manage events and organizer-owned categories, monitor ticket volume and revenue in real time, and review attendee rosters for managed events.
- **Administrators:** Monitor platform-wide gross revenue, ticket volume, active event counts, and the complete verified payment ledger.

## Technical & Compliance Constraints

- **Stack:** Django 6.1 (server templates + `django-cotton` + `django-tables2` + `neapolitan` + `django-allauth`), HTMX 2.x with HTML partials, Tailwind CSS v4, native HTML Popover API, and minimal strict TypeScript (`app.ts` IIFE bundle).
- **Strict Content Security Policy:** Production enforces `default-src 'self'` and `style-src 'self'` (zero inline `style=` attributes, zero `<style>` tags in templates, zero third-party font/CDN requests).
- **Accessibility & Copy:** WCAG 2.2 AA contrast and keyboard navigation across all screens, WCAG 2.2.2 Pause/Resume control on live-polling regions, and formal, emoji-free interface copy.
