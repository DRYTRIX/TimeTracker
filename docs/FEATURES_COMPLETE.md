# TimeTracker - Complete Features Documentation

**Version:** See `setup.py` for current version (single source of truth).  
**Last Updated:** 2026-11-25

**Navigation:** Many features are optional (see Admin → Module Management). Reports are available from the top-level **Reports** sidebar link (or **Finance & Expenses → Reports** for Report Builder, Saved Views, Scheduled Reports). Time entries export is under **Time entries** (overview page).

---

## Table of Contents

1. [Overview](#overview)
2. [Time Tracking Features](#time-tracking-features)
3. [Project Management](#project-management)
4. [Task Management](#task-management)
5. [Client Management](#client-management)
6. [CRM Features](#crm-features)
7. [Invoicing & Billing](#invoicing--billing)
8. [Financial Management](#financial-management)
9. [Reporting & Analytics](#reporting--analytics)
10. [User Management & Security](#user-management--security)
11. [Productivity Features](#productivity-features)
12. [User Experience & Interface Enhancements](#user-experience--interface-enhancements) 🆕
13. [Administration](#administration)
14. [Integration & API](#integration--api)
15. [Technical Features](#technical-features)

---

## Overview

TimeTracker is a comprehensive, self-hosted time tracking and project management application designed for freelancers, teams, and businesses. This document provides a complete overview of all available features.

---

## Time Tracking Features

### Core Time Tracking

#### 1. **One-Click Timers**
- Start tracking time with a single click
- Quick timer start from dashboard, projects, or tasks
- **Header timer button** — One-click start/stop from any page (round icon between Chat and Help)
- Visual timer display with running time
- Multiple timer support (configurable)

#### 2. **Persistent Timers**
- Server-side timer persistence
- Timers continue running after browser closes
- Automatic timer recovery on login
- Cross-device synchronization

#### 3. **Manual Time Entry**
- Add historical time entries
- **Break field (HH:MM)** — Optional break duration; effective duration = (end − start) − break. Suggest button uses default rules (e.g. >6 h → 30 min). See [Break Time Feature](BREAK_TIME_FEATURE.md).
- Flexible date/time selection
- Notes and tags support
- Billable/non-billable flagging
- Project and task association
- **Hours-only / duration** — Dashboard Log Time and manual entry with only worked time place the entry after the last entry that day (or at 09:00); API accepts `date` + `duration_seconds`
- **Bulk mark billable / non-billable** — Bulk Actions on `/time-entries` (skips invoiced and running timers)
- **Overtime notes** — Soft note past your daily norm; stronger nudge past 12 h (`OVERWORK_NOTES=false` to disable)

#### 3a. **Timesheet (Time → Track)**
- Day and week timesheet for logging your own hours (`timesheet` module; on by default)
- Day: tabs per weekday, Track time / Start timer from a row, Edit / Delete
- Week: grid by project+task and day; save on blur; Undo when clearing a cell
- With the module off, Track opens the dashboard as before

#### 4. **Timer Management**
- Start, stop, pause, and resume timers
- **Break time (Issue #561)** — Pause a running timer so time while paused counts as break; on resume, that time is added to the entry’s break. Stored duration = (end − start) − break. See [Break Time Feature](BREAK_TIME_FEATURE.md).
- **Dashboard timer widget**: Pause (accumulates break) and Stop; one-click "Resume (project)" to continue with the same project/task/notes; quick time adjustment (−15 / −5 / +5 / +15 min) while running
- Edit active timers
- Delete timers
- Timer history and audit trail
- Timer duplication for recurring work

#### 5. **Idle Detection**
- Automatic pause after configurable idle time
- Configurable idle timeout (default: 30 minutes)
- User notification on idle detection
- Manual resume after idle pause

### Advanced Time Tracking

#### 6. **Bulk Time Entry**
- Create multiple time entries at once
- Consecutive day entry with weekend skipping
- Batch project/task assignment
- Bulk notes and tags application
- Date range selection

#### 7. **Time Entry Templates**
- Save common time entries as templates
- Quick template application
- Template categories and organization
- One-click timer start from templates
- Template editing and management

#### 8. **Time Entry Duplication**
- Duplicate existing time entries
- Quick copy with date adjustment
- Preserve notes, tags, and project associations
- Batch duplication support

#### 9. **Time Rounding**
- Configurable rounding intervals (1, 5, 15 minutes)
- Per-project rounding rules
- Automatic rounding on entry save
- Rounding preference settings

#### 10. **Calendar View**
- Visual calendar interface for time entries
- Month, week, and day views
- Drag-and-drop time entry editing
- Calendar event creation
- Agenda view with upcoming deadlines

#### 11. **Focus Sessions (Pomodoro)**
- Pomodoro-style focus session tracking
- Configurable session lengths
- Break tracking (short and long breaks)
- Cycle completion tracking
- Interruption logging
- Session notes and outcomes

#### 12. **Recurring Time Blocks**
- Weekly recurring time block templates
- Weekday selection (Mon-Sun)
- Time window definition (start/end times)
- Automatic time entry generation
- Active/inactive block management
- Date range activation windows

#### 13. **Real-time Updates**
- WebSocket support for live updates
- Cross-device timer synchronization
- Real-time dashboard updates
- Live collaboration features

---

## Project Management

### Core Project Features

#### 14. **Project Creation & Management**
- Unlimited projects
- Project name, description, and status
- Client association
- Project archiving and activation
- Project deletion (soft delete)

#### 15. **Project Details**
- Project dashboard with overview
- Time tracking summary
- Budget tracking
- Task list integration
- Team member assignments
- Project notes and documentation

#### 16. **Project Status Management**
- Active/Archived/Inactive status
- Status change history
- Bulk status updates
- Status-based filtering

#### 17. **Project Budgeting**
- Budget amount setting
- Budget consumption tracking
- Budget alerts and notifications
- Burn rate calculation
- Budget vs actual reporting
- Budget forecasting

#### 18. **Project Costs**
- Track direct project expenses
- **Categories from Expense categories** (Admin) via `category_id` (legacy `category` string kept for one release)
- Cost date tracking
- Cost amount and currency
- Recurring monthly costs
- Cost reporting and analytics
- Integration with budget tracking and invoice step 1 / draft Project costs block

#### 19. **Extra Goods & Services**
- Add non-time-based line items to projects
- Product/service catalog
- Quantity and pricing
- Integration with invoicing
- Goods management per project

#### 20. **Project Favorites**
- Mark projects as favorites
- Quick access to favorite projects
- Favorite project dashboard widget
- Personal project organization

#### 21. **Project Export**
- CSV export of project data
- Time entry export per project
- Project report generation
- Bulk export capabilities

#### 22. **Project Dashboard**
- Visual project overview
- Time tracking charts
- Budget status indicators
- Task completion metrics
- Team activity feed
- Recent time entries

---

## Task Management

### Core Task Features

#### 23. **Task Creation & Management**
- Unlimited tasks per project
- Task name, description, and status
- Task priority levels (Low, Medium, High, Urgent)
- Task assignment to users
- Task due dates and deadlines
- Task tags and categorization

#### 24. **Task Status Tracking**
- Customizable status workflow
- Status-based filtering
- Bulk status updates
- Status change history
- Task completion tracking

#### 25. **Task Priorities**
- Priority level assignment
- Priority-based sorting
- Priority filtering
- Bulk priority updates
- Visual priority indicators

#### 26. **Task Assignment**
- Assign tasks to team members
- Multiple assignee support
- Assignment notifications
- "My Tasks" view
- Overdue tasks tracking

#### 27. **Task Comments**
- Threaded comments on tasks
- Comment editing and deletion
- @mention support
- Comment notifications
- Activity feed integration

#### 28. **Kanban Board**
- Visual drag-and-drop task management
- Customizable columns
- Column reordering
- Task movement between columns
- Column status mapping
- Board filtering and search
- Auto-refresh functionality

#### 29. **Task Board View**
- List view of tasks
- Table view with sorting
- Card view for visual management
- Task grouping options
- Customizable columns

#### 30. **Task Filtering & Search**
- Filter by project, status, priority, assignee
- Date range filtering
- Tag-based filtering
- Full-text search
- Saved filters

#### 31. **Task Export**
- CSV export of tasks
- Filtered export support
- Task detail export
- Bulk export capabilities

#### 32. **Task Activity Tracking**
- Automatic activity logging
- Status change tracking
- Assignment changes
- Comment activity
- Activity feed per task

#### 33. **Bulk Task Operations**
- Bulk delete tasks
- Bulk status updates
- Bulk priority changes
- Bulk assignment
- Bulk project move
- Multi-select task operations

---

## Client Management

### Core Client Features

#### 34. **Client Creation & Management**
- Unlimited clients
- Client name, company, and contact information
- Client address and billing details
- Client status (Active/Inactive)
- Client archiving

#### 35. **Client Details**
- Client dashboard
- Associated projects list
- Total time tracked
- Total revenue
- Invoice history
- Payment history

#### 36. **Client Notes**
- Internal notes about clients
- Note creation and editing
- Note history
- Private notes (admin only)
- Note search and filtering

#### 37. **Client Billing Rates**
- Per-client hourly rates
- Rate override per project
- Rate history tracking
- Multi-currency support
- Rate-based invoicing

#### 38. **Client Prepaid Consumption**
- Track prepaid hours/credits
- Automatic deduction from prepaid balance
- Prepaid balance reporting
- Prepaid expiration tracking

#### 39. **Client Export**
- CSV export of client data
- Client report generation
- Associated data export

---

## CRM Features

### Contact Management

#### 40. **Multiple Contacts per Client**
- Unlimited contacts per client
- Contact information (name, email, phone, mobile)
- Contact title and department
- Contact roles (primary, billing, technical, contact)
- Primary contact designation
- Contact tags and notes
- Contact status (active/inactive)

#### 41. **Contact Communication History**
- Track all communications with contacts
- Communication types (email, call, meeting, note, message)
- Communication direction (inbound, outbound)
- Communication dates and follow-up dates
- Link communications to projects, quotes, deals
- Communication status tracking
- Full communication history per contact

### Sales Pipeline Management

#### 42. **Deal/Opportunity Tracking**
- Create and manage sales deals
- Deal stages (prospecting, qualification, proposal, negotiation, closed_won, closed_lost)
- Deal value and currency
- Win probability (0-100%)
- Expected close date
- Weighted value calculation (value × probability)
- Deal status (open, won, lost, cancelled)
- Loss reason tracking (optional field for lost deals, suggests the reasons used before)

#### 43. **Visual Pipeline View**
- Kanban-style pipeline visualization
- Deal cards by stage
- Drag-and-drop deal movement between stages
- Pipeline filtering by owner
- Deal count per stage
- Quick deal details
- Weighted deal forecast report
- Deal results report (win rate, median days to close, loss reasons)

#### 44. **Deal Activities**
- Track activities on deals
- Activity types (call, email, meeting, note, stage_change, status_change)
- Activity dates and due dates
- Activity status (completed, pending, cancelled)
- Activity history per deal

#### 45. **Deal Relationships**
- Link deals to clients
- Link deals to contacts
- Link deals to leads
- Link deals to quotes
- Link deals to projects
- Deal owner assignment

### Lead Management

#### 46. **Lead Capture & Management**
- Create and manage leads
- Lead information (name, company, email, phone)
- Lead title and source tracking
- Lead status (new, contacted, qualified, converted, lost)
- Lead scoring (0-100)
- Estimated value
- Lead tags and notes

#### 47. **Lead Conversion**
- Convert leads to clients
- Convert leads to deals
- Automatic contact creation from lead
- Conversion tracking
- Conversion date and user
- Lead conversion history

#### 48. **Lead Activities**
- Track activities on leads
- Activity types (call, email, meeting, note, status_change, score_change)
- Activity dates and due dates
- Activity status tracking
- Activity history per lead

#### 49. **Lead Scoring**
- Manual lead scoring (0-100)
- Score-based filtering
- Score-based sorting
- Visual score indicators
- Score history tracking (auto `score_change` activities on edit)
- Lead source analytics report

---

## Invoicing & Billing

### Core Invoicing Features

#### 50. **Invoice Creation**
- **Two-step create** — Step 1 (`/invoices/new`): client, Who bills whom, period, projects, Show hours as, expenses & costs → Create draft
- Draft page with time entries under each hours line, goods, expenses and costs; Mark as issued; More actions (full page, add goods, duplicate)
- An issued invoice's edit page shows what can still change and links to Cancel and reissue or a credit note
- Custom / manual hours lines and other items
- Per-invoice currency
- Project **Invoices** page (`/projects/<id>/invoices`)

#### 51. **Invoice Management**
- Invoice list view with filtering (including **Issued**)
- Invoice status tracking (Draft, Issued, Sent, Paid, Overdue, Cancelled)
- Invoice editing (draft) and locked issued invoices (notes/terms/due date still editable)
- **Cancel and reissue** (or only cancel); credit notes when payments exist
- Invoice duplication / deletion (draft)
- Bulk invoice operations
- Billing badges on time entries (Billed / On draft / Non-billable / Marked paid)

#### 42. **Invoice Items**
- Time entry line items (`kind` time / manual / manual_hours / cost) with `invoice_time_links`
- Expense and project cost lines
- Custom line items
- **Show hours as** layouts and **Line description** templates; **Show costs as**
- Item descriptions and quantities; rate per entry (user → project → client)
- Per-line tax rates, discounts, and explicit line ordering

#### 43. **Invoice Generation from Time**
- Select time entries for invoicing (web + API `from-time-entries` / `generate-from-time`)
- Optional `hours_layout` and `line_template`
- Billable hours calculation with prepaid plan application
- Rate application per entry; warnings when rate is 0
- One-billing rule via `invoice_time_links` (409 if already invoiced)

#### 44. **Invoice Templates**
- **Admin → Invoice templates**: **HTML templates** (sandboxed Jinja + WeasyPrint) and **Visual layout** (Konva designer)
- Template selection per invoice; Settings (and legal entity) default
- HTML upload/download/duplicate; live preview; version history
- Built-in read-only `simple` HTML template

#### 45. **PDF Invoice Export**
- Professional PDF generation (HTML template or Visual layout)
- Customizable PDF layout / branding (logo)
- PDF preview and download
- E-invoice embeds where configured (Factur-X / ZUGFeRD, etc.)

#### 45a. **Legal entities**
- **Seller** (`billing_entities`): Admin → Legal entities; From / Pay to; invoice defaults; number series per client with a printed number, given when the invoice is issued
- **Buyer** (`client_entities`): client Legal entities card; Bill to + buyer snapshot on PDF
- Guide: [Legal entities](LEGAL_ENTITIES.md)

#### 46. **Invoice Status Management**
- Status workflow (Draft → **Issued** → Sent → Paid / Overdue; Cancelled)
- Mark as issued; leaving draft via send/payment also marks time billed
- Overdue invoice detection (APScheduler daily 09:00 → status `overdue`, staff + client notify, `invoice.overdue` webhook)
- Configurable reminder policies with multi-step offsets and optional late fees (Admin → Reminder policies)
- Bulk status updates (skips cancel when invoice has payments)
- Status-based filtering
- See [Invoice reminders and recurring](features/INVOICE_REMINDERS_AND_RECURRING.md)

#### 47. **Tax Calculation**
- Automatic tax calculation
- Multiple tax rates
- Tax rules per client/project
- Tax inclusion/exclusion
- Tax reporting

#### 48. **Multi-Currency Support**
- Multiple currency support
- Currency selection per invoice
- Exchange rate tracking
- Currency conversion
- Multi-currency reporting

#### 49. **Recurring Invoices**
- Recurring invoice templates
- Daily, weekly, monthly, yearly recurrence (with interval)
- Automatic invoice generation (APScheduler daily 08:00)
- Optional auto-include of unbilled time entries; optional auto-send
- Recurring invoice management (web + `/api/v1/recurring-invoices`)
- Next generation date tracking
- See [Invoice reminders and recurring](features/INVOICE_REMINDERS_AND_RECURRING.md)

#### 50. **Invoice Email**
- Email invoice to clients
- Email template customization
- Email delivery tracking
- Email history
- Automated email sending

#### 51. **Invoice Numbering**
- Automatic invoice numbering
- Custom numbering format
- Number sequence management
- Number prefix/suffix

#### 52. **Invoice Export**
- CSV export of invoices
- Excel export
- PDF export
- E-invoicing: Peppol/UBL, Factur-X/ZUGFeRD, XRechnung, FatturaPA/SDI ([FATTURAPA_SDI.md](admin/configuration/FATTURAPA_SDI.md))
- Credit notes (web + `/api/v1/credit-notes`, PDF/UBL/FatturaPA)
- Bulk export
- Filtered export

---

## Financial Management

### Expense Tracking

#### 53. **Expense Recording**
- Track business expenses
- Expense amount and currency
- Expense date tracking
- Vendor information
- Receipt attachment
- Expense categories

#### 54. **Expense Categories**
- Customizable expense categories
- Category management
- Category-based reporting
- Category filtering

#### 55. **Expense Approval Workflow**
- Multi-stage approval process
- Approval status tracking
- Admin approval required
- Approval notifications
- Approval history

#### 56. **Expense Reimbursement**
- Track reimbursement status
- Reimbursement amount tracking
- Reimbursement date
- Reimbursement method
- Reimbursement reporting

#### 57. **Billable Expenses**
- Mark expenses as billable
- Add billable expenses to invoices
- Expense markup
- Expense-to-invoice integration

#### 58. **Expense Filtering & Search**
- Filter by category, status, date range
- Vendor search
- Amount range filtering
- Billable/non-billable filter
- Receipt status filter

#### 59. **Expense Export**
- CSV export of expenses
- Expense report generation
- Category-based export

### Payment Tracking

#### 60. **Payment Recording**
- Record payments against invoices
- Payment amount and currency
- Payment date tracking
- Payment method tracking
- Payment reference numbers

#### 61. **Payment Methods**
- Bank transfer
- Cash
- Check
- Credit card
- Debit card
- PayPal
- Stripe
- Wire transfer
- Other methods

#### 62. **Payment Status**
- Payment status tracking (Completed, Pending, Failed, Refunded)
- Partial payment support
- Payment history per invoice
- Outstanding amount calculation

#### 63. **Payment Gateway Integration**
- Gateway transaction ID tracking
- Gateway fee recording
- Net amount calculation
- Gateway-specific fields

#### 64. **Payment Statistics**
- Payment summary statistics
- Payment method breakdown
- Payment status analytics
- Monthly payment trends
- Payment reporting

### Additional Financial Features

#### 65. **Mileage Tracking**
- Track business mileage
- Mileage rate calculation
- Mileage reimbursement
- Mileage reporting

#### 66. **Per Diem Tracking**
- Per diem rate management
- Per diem expense tracking
- Per diem reporting
- Rate configuration

---

## Reporting & Analytics

### Core Reporting Features

#### 67. **Time Reports**
- Time entry reports by project, user, date range
- Billable vs non-billable breakdown
- Time summary reports
- Detailed time reports
- Custom date ranges

#### 68. **Project Reports**
- Project time summary
- Project budget reports
- Project cost reports
- Project profitability analysis
- Project completion metrics

#### 69. **User Reports**
- Individual user time reports
- User productivity metrics
- User activity reports
- User performance comparison
- User time goals tracking

#### 70. **Invoice Reports**
- Invoice summary reports
- Payment reports
- Outstanding invoice reports
- Receivables aging by client and currency (**Reports → Receivables Aging**), with CSV export: not due, 1-30, 31-60, 61-90 and over 90 days past due
- Revenue reports
- Invoice status reports

#### 71. **Expense Reports**
- Expense summary by category
- Expense trends
- Reimbursement reports
- Billable expense reports

#### 72. **Saved Filters**
- Save frequently used report filters
- Quick filter application
- Filter sharing (admin)
- Filter management

#### 73. **Report Export**
- CSV export of reports
- Excel export
- PDF report generation
- Scheduled report emails

### Analytics Dashboard

#### 74. **Visual Dashboards**
- Charts and graphs for insights
- Time tracking visualizations
- Revenue charts
- Project status overview
- User activity metrics

#### 75. **Hours Analytics**
- Hours by day, week, month
- Hours by project
- Hours by user
- Hours by hour of day
- Billable vs non-billable charts

#### 76. **Revenue Analytics**
- Revenue trends over time
- Revenue by project
- Revenue by client
- Payment analytics
- Revenue vs payments comparison

#### 77. **Project Analytics**
- Project efficiency metrics
- Budget consumption trends
- Burn rate analysis
- Completion estimates
- Resource allocation analysis

#### 78. **Task Analytics**
- Task completion rates
- Task duration analysis
- Task priority distribution
- Task assignment metrics
- Task status trends

#### 79. **Overtime Tracking**
- Overtime hour calculation
- Overtime reporting
- Overtime trends
- Overtime alerts
- Soft overtime notes when logging past daily norm / 12 h (see Manual Time Entry)

#### 80. **Weekly Trends**
- Weekly time trends
- Week-over-week comparison
- Weekly goal tracking
- Weekly summary reports

#### 81. **Budget Alerts & Forecasting**
- Budget consumption monitoring
- Budget threshold alerts (80%, 100%)
- Over-budget alerts
- Burn rate calculation
- Completion date estimation
- Cost trend analysis
- Resource allocation breakdown

#### 82. **Weekly Time Goals**
- Set weekly hour targets
- Track progress against goals
- Goal status management (Active, Completed, Failed, Cancelled)
- Goal statistics and success rate
- Daily breakdown of goal progress
- Streak tracking

---

## User Management & Security

### User Management

#### 83. **User Accounts**
- User creation and management
- Username-based authentication
- User profiles with avatars
- User roles and permissions
- User activation/deactivation
- User deletion

#### 84. **Profile Management**
- User profile editing
- Avatar upload
- Profile picture management
- Personal settings
- Timezone preferences
- Language preferences

#### 85. **Role-Based Access Control (RBAC)**
- Granular permission system
- Custom roles creation
- Role assignment to users
- Permission categories
- System roles (Super Admin, Admin, Manager, User, Viewer)
- Permission checking in code and templates

#### 86. **Authentication Methods**
- Username-only authentication
- OIDC/SSO support (Azure AD, Authelia, etc.)
- Session management
- Secure cookie handling
- Session timeout configuration

#### 87. **API Tokens**
- Generate API tokens for integrations
- Token scopes and permissions
- Token expiration
- Token management
- Token security

#### 88. **User Preferences**
- Timezone settings
- Date format preferences
- Time format preferences
- Currency preferences
- Language selection
- Notification preferences

---

## Productivity Features

### Navigation & Search

#### 89. **Command Palette**
- Keyboard-driven navigation (Ctrl+K / Cmd+K)
- Quick action execution
- Search across all features
- Command shortcuts
- Context-aware commands

#### 90. **Keyboard Shortcuts**
- Global shortcuts (Ctrl+K for search, Ctrl+/ for command palette)
- Navigation shortcuts (g d for dashboard, g p for projects)
- Action shortcuts (c p for create project, t s for start timer)
- Table shortcuts (Ctrl+A for select all, Delete for delete)
- Editing shortcuts (Ctrl+S for save, Escape for close)
- Customizable shortcuts

#### 91. **Quick Search**
- Fast search across projects, tasks, clients
- Search suggestions
- Recent searches
- Search filters
- Keyboard shortcut: Ctrl+K

#### 92. **Activity Feed**
- Recent activity tracking
- Activity by user, project, task
- Activity filtering
- Activity notifications
- Activity history

### Notifications

#### 93. **Email Notifications**
- Configurable email alerts
- Task assignment notifications
- Invoice notifications
- Deadline reminders
- Weekly summaries

#### 94. **Toast Notifications**
- In-app notifications
- Success/error messages
- Action confirmations
- Real-time updates
- Notification history

#### 95. **Weekly Summaries**
- Optional weekly time tracking summaries
- Email delivery
- Summary customization
- Summary scheduling

---

## User Experience & Interface Enhancements

### Enhanced Data Tables

#### 96. **Enterprise-Grade Tables**
- Sortable columns (click headers to sort)
- Bulk selection with checkboxes
- Column resizing (drag column borders)
- Inline editing (double-click cells)
- Bulk actions bar (appears when items selected)
- Export to CSV functionality
- Column visibility toggle
- Row highlighting on hover
- Responsive table layout (card view on mobile)

#### 97. **Enhanced Search Experience**
- Instant search with autocomplete
- Recent searches tracking
- Categorized search results
- Search suggestions
- Live search with debouncing
- Search filter badges
- Quick filter presets
- Keyboard shortcut: Ctrl+K

### Data Visualization

#### 98. **Interactive Charts**
- Chart.js integration
- 6 chart types (line, bar, doughnut, progress, sparkline, stacked)
- Responsive charts
- Export charts as images
- Custom color schemes
- Animation support
- Data-driven visualizations
- Chart customization options

### Design System

#### 99. **Unified Component Library**
- 20+ reusable UI components
- Consistent design tokens
- Standardized buttons, cards, badges
- Page headers with breadcrumbs
- Empty states with guidance
- Loading skeleton components
- Alert and notification components
- Modal and dialog components

#### 100. **Form UX Enhancements**
- Auto-save with indicators
- Form state persistence
- Inline validation
- Smart defaults
- Keyboard shortcuts (Cmd+Enter)
- Loading states
- Error handling with helpful messages

### Navigation & Context

#### 101. **Header Quick Access**
- Chat, Timer, and Help buttons grouped in the header
- Round icon buttons, vertically aligned, evenly spaced
- One-click timer start/stop from any page
- Help button links to documentation; Chat opens team chat (when enabled)
- Unread badge on the floating chat button and in the top bar Chat menu item

#### 101b. **Team Chat workspace (`/chat`)**
- Three-pane Slack-style workspace: sidebar (starred, channels, DMs with unread/presence), message timeline (grouping, day dividers, infinite scroll), and collapsible thread / channel info / search panel
- Session REST API under `/api/chat/*` with CSRF; token API under `/api/v1/team-chat/*`; Socket.IO realtime (`chat_join`/`chat:message:*`) with 10s polling fallback
- Composer: markdown (server-rendered `message_html`), `@` mentions scoped to channel members, emoji picker, multi-file upload, drag-and-drop, slash commands (`/tt`, `/task`, `/topic`, `/invite`, `/mute`), per-channel drafts in `localStorage`
- Threads, edit/delete, reactions, pins, search, starring, and per-channel notification levels
- Modals: create channel, browse/join public channels, new direct / group DM (escaped user list)
- Floating widget shares the same JS core (`chat-widget` bundle): conversation list → single thread, live unread badge (widget + top bar), hidden while on `/chat`
- Deep links: `/chat?channel={id}`; legacy `/chat/channels/{id}` redirects into the workspace
- TimeTracker integration: auto project channels + member sync, system/card messages from task/project/invoice events, rich `#task-123` cards, log-time / create-task from a message

#### 102. **Breadcrumb Navigation**
- Context-aware breadcrumb trails
- Quick navigation to parent pages
- Integrated in page headers
- Responsive breadcrumb layout

#### 103. **Recently Viewed & Favorites**
- Recently viewed items tracking
- Favorites system for quick access
- Quick access dropdowns
- LocalStorage persistence
- Cross-session persistence

### User Feedback & Guidance

#### 104. **Enhanced Empty States**
- Beautiful, actionable empty states
- Context-specific guidance
- Quick action buttons
- Helpful illustrations
- Call-to-action messages

#### 105. **Loading States**
- Skeleton loading components
- Progress indicators
- Loading animations
- Context-aware loading states
- Non-blocking loading feedback

#### 106. **Interactive Onboarding**
- Step-by-step product tours
- Interactive tutorials
- Element highlighting
- Skip/back/next navigation
- Progress indicators
- Auto-start for new users

### Progressive Web App (PWA)

#### 107. **PWA Capabilities**
- Install as mobile app
- Offline support
- Background sync for time entries
- App shortcuts (4 shortcuts)
- Push notification support (ready)
- Share target integration
- Service worker caching

### Accessibility

#### 108. **Accessibility Features**
- WCAG 2.1 AA compliant
- Full keyboard navigation
- Screen reader support
- ARIA labels and roles
- Focus management
- Reduced motion support
- High contrast mode
- Semantic HTML structure

---

## Administration

### System Administration

#### 109. **Admin Dashboard**
- System overview
- User management
- System settings
- Health monitoring
- Quick statistics

#### 110. **System Settings**
- Application configuration
- Timer settings (idle timeout, rounding)
- User management settings
- Security settings
- Email configuration
- Telemetry settings

#### 111. **User Management**
- Create, edit, delete users
- User role assignment
- User activation/deactivation
- User permission management
- User activity monitoring

#### 112. **Backup & Restore**
- Manual backup creation
- Scheduled backups
- Backup download
- Backup restoration
- Backup management

#### 113. **Logo & Branding**
- Company logo upload
- Logo management
- Logo removal
- Logo in PDF invoices
- Logo in email templates

#### 114. **PDF Layout Customization**
- Customizable PDF invoice layout
- PDF template editor
- Layout preview
- Default layout setting
- Layout reset

#### 115. **Email Configuration**
- SMTP server configuration
- Email template management
- Email sending test
- Email delivery status
- Email template editing

#### 116. **Telemetry Management**
- Telemetry enable/disable
- Telemetry data viewing
- Privacy settings
- Analytics configuration

#### 117. **Audit Logs**
- System activity logging
- User action tracking
- Entity change history
- Audit log filtering
- Audit log export

#### 118. **OIDC/SSO Configuration**
- OIDC provider setup
- SSO configuration
- User mapping
- OIDC debugging
- SSO testing

---

## Integration & API

### REST API

#### 119. **REST API v1**
- Comprehensive REST API
- Token-based authentication
- JSON request/response
- Pagination support
- Error handling

#### 120. **API Endpoints**
- Projects API (CRUD)
- Time Entries API (CRUD; preview; bulk billable/project/task; duration-only create)
- Tasks API (CRUD)
- Clients API (CRUD)
- Invoices API (CRUD; from-time; generate-from-time; items; currency_code)
- Users API (read)
- Reports API (summary, unbilled, expenses, missing-hours, budget)
- Expense categories API

#### 120a. **MCP server**
- Optional Model Context Protocol sidecar (`mcp_server/`) — stdio + Streamable HTTP
- Role-scoped tools over `/api/v1`; admin billing tools; writes require `confirm=true`
- Compose profile `mcp`; see [MCP.md](integrations/MCP.md)

#### 121. **API Authentication**
- API token generation
- Bearer token authentication
- API key header authentication
- Token scopes
- Token permissions

#### 122. **API Documentation**
- OpenAPI/Swagger specification
- Interactive API docs
- Endpoint documentation
- Request/response examples
- Authentication guide

### Import/Export

#### 123. **Data Import**
- CSV import of time entries
- Project import
- Client import
- Task import
- Import validation
- Import error handling

#### 124. **Data Export**
- CSV export of all data types
- Excel export
- PDF export
- Bulk export
- Filtered export
- Scheduled exports

---

## Technical Features

### Deployment & Infrastructure

#### 125. **Docker Support**
- Docker Compose configuration
- Multiple deployment profiles
- Production-ready setup
- Development setup
- Local testing setup

#### 126. **Database Support**
- PostgreSQL for production
- SQLite for testing/development
- Database migrations (Alembic)
- Migration management
- Database backup/restore

#### 127. **HTTPS Support**
- Automatic HTTPS setup
- Self-signed certificates
- mkcert integration
- Manual certificate setup
- SSL/TLS configuration

#### 128. **Monitoring Stack**
- Prometheus metrics
- Grafana dashboards
- Loki log aggregation
- Promtail log shipping
- Health check endpoints

#### 129. **Internationalization (i18n)**
- Multiple language support
- Translation system
- Language switching
- Locale-based formatting
- Timezone handling

#### 130. **Progressive Web App (PWA)**
- Install as mobile app
- Offline support
- App manifest
- Service worker
- Mobile optimization

#### 130. **Responsive Design**
- Mobile-friendly interface
- Tablet optimization
- Desktop experience
- Touch-friendly controls
- Adaptive layouts

#### 131. **Real-time Features**
- WebSocket support
- Live timer updates
- Real-time notifications
- Cross-device sync
- Collaborative features

#### 132. **Performance**
- Database query optimization
- Caching strategies
- Lazy loading
- Pagination
- Efficient data loading

---

## Feature Summary by Category

### Time Tracking (13 features)
Timer management, manual entry, bulk entry, templates, calendar view, focus sessions, recurring blocks, idle detection, rounding, duplication, real-time updates

### Project Management (9 features)
Project CRUD, budgeting, costs, extra goods, favorites, export, dashboard, status management

### Task Management (11 features)
Task CRUD, Kanban board, comments, priorities, assignment, filtering, export, activity tracking, bulk operations

### Client Management (6 features)
Client CRUD, notes, billing rates, prepaid consumption, export

### CRM Features (10 features)
Multiple contacts per client, communication history, deal tracking, pipeline view, deal activities, lead management, lead conversion, lead activities, lead scoring

### Invoicing (13 features)
Invoice creation, templates, PDF export, status management, tax calculation, multi-currency, recurring invoices, email, numbering, export

### Financial Management (14 features)
Expense tracking, categories, approval workflow, reimbursement, billable expenses, payment tracking, methods, gateway integration, statistics, mileage, per diem

### Reporting & Analytics (16 features)
Time reports, project reports, user reports, invoice reports, expense reports, saved filters, dashboards, hours analytics, revenue analytics, project analytics, task analytics, overtime, weekly trends, budget alerts, forecasting, weekly goals

### User Management & Security (6 features)
User accounts, profiles, RBAC, authentication, API tokens, preferences

### Productivity (7 features)
Command palette, keyboard shortcuts, quick search, activity feed, email notifications, toast notifications, weekly summaries

### User Experience & Interface (12 features)
Enterprise-grade tables, enhanced search, interactive charts, unified component library, form UX enhancements, breadcrumb navigation, recently viewed & favorites, enhanced empty states, loading states, interactive onboarding, PWA capabilities, accessibility features

### Administration (10 features)
Admin dashboard, system settings, user management, backup/restore, logo/branding, PDF layout, email configuration, telemetry, audit logs, OIDC/SSO

### Integration & API (6 features)
REST API, API endpoints, authentication, documentation, import, export

### Technical (9 features)
Docker, database support, HTTPS, monitoring, i18n, PWA, responsive design, real-time, performance

---

## Total Feature Count

**140+ Features** across 14 major categories

---

## Getting Started with Features

### For New Users
1. Start with **Time Tracking** - Learn to track your time
2. Create **Projects** - Organize your work
3. Set up **Clients** - Manage your relationships
4. Generate **Invoices** - Bill for your time
5. Explore **Reports** - Understand your productivity

### For Teams
1. Set up **User Management** - Add team members
2. Configure **Permissions** - Control access
3. Use **Task Management** - Assign and track work
4. Monitor **Analytics** - Track team performance
5. Set **Budget Alerts** - Manage project budgets

### For Administrators
1. Configure **System Settings** - Customize the application
2. Set up **Email** - Enable notifications
3. Configure **Backups** - Protect your data
4. Set up **HTTPS** - Secure your installation
5. Enable **Monitoring** - Track system health

---

## Related Documentation

- [Getting Started Guide](GETTING_STARTED.md)
- [Installation Guide](DOCKER_COMPOSE_SETUP.md)
- [API Documentation](REST_API.md)
- [Task Management](TASK_MANAGEMENT_README.md)
- [Invoice System](INVOICE_FEATURE_README.md)
- [Client Management](CLIENT_MANAGEMENT_README.md)
- [Expense Tracking](EXPENSE_TRACKING.md)
- [Payment Tracking](PAYMENT_TRACKING.md)
- [Budget Alerts](BUDGET_ALERTS_AND_FORECASTING.md)
- [Weekly Goals](WEEKLY_TIME_GOALS.md)
- [Advanced Permissions](ADVANCED_PERMISSIONS.md)
- [Layout & UX Improvements](features/LAYOUT_IMPROVEMENTS_COMPLETE.md) 🆕
- [High-Impact Features](implementation-notes/HIGH_IMPACT_SUMMARY.md) 🆕
- [UX Implementation Summary](implementation-notes/IMPLEMENTATION_COMPLETE_SUMMARY.md) 🆕

---

**Note:** This document is maintained to reflect all current features. For the most up-to-date feature list, refer to the main [README.md](../README.md) and individual feature documentation files.
