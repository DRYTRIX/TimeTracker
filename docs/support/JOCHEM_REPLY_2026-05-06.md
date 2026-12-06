# Draft reply — Jochem (Docker evaluation)

Hi Jochem,

Thank you for the thorough evaluation feedback — these are exactly the kinds of details that help us improve the product.

**1 / 1a — Non-billable default for your company client**  
You were right to expect this. We have added a **Billable client** setting on each client. When it is unchecked (e.g. your own company for internal hours):

- New time entries for that client default to **non-billable** and the checkbox is locked.
- Projects under that client **cannot** be marked billable (UI and server enforce this).
- Turning a client non-billable also updates its existing projects.

External clients stay billable by default; their projects and entries inherit as usual.

**1b — Expand details by default**  
Under **Settings → Display Preferences** there is now **Expand “More details” when logging time**. Turn that on and notes / tags / billable stay visible without expanding each time.

**2 — Round the day’s raw total, then invoice**  
That workflow (sum raw time per day → round that daily total to 15 minutes → use those daily figures on reports/invoices) is **not available yet**. Today, rounding is applied **per time entry** when it is saved (Admin Settings: interval 15 minutes, method nearest/up/down). Reports and invoices then sum those stored values. Daily-then-round is on our radar as a follow-up if you need that exact billing model.

**3 — Multiple full admins**  
Yes — multiple real admins are supported. Only a **Super Admin** can assign the **Admin** role in **Admin → Users** (this is intentional so managers cannot escalate themselves). After the latest fix, the installation bootstrap admin is a Super Admin (existing installs are healed on restart). From there: **Admin → Users → Edit** → role **Admin** for each colleague. Alternatives: add usernames to `ADMIN_USERNAMES`, or `flask create-admin`.

Happy to walk through any of this on your instance if useful.

Kind regards,  
Drytrix
