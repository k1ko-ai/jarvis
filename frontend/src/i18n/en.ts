const en = {
  app: { name: "JARVIS", loading: "Loading…", retry: "Retry", cancel: "Cancel", save: "Save", saved: "Saved", delete: "Delete", edit: "Edit", create: "Create", close: "Close", confirm: "Confirm", all: "All", none: "—", loadMore: "Load more", error: "Something went wrong", backendDown: "Backend is unreachable" },
  nav: { dashboard: "Dashboard", tasks: "Tasks", projects: "Projects", activity: "Activity", settings: "Settings", menu: "Menu" },
  status: { ok: "Online", degraded: "Degraded", offline: "Offline", stopped: "Stopped" },
  stop: { button: "Emergency Stop", active: "Emergency Stop is active", resume: "Resume", resumeTitle: "Resume JARVIS", resumeHint: "Enter your PIN to turn Emergency Stop off.", done: "Emergency Stop activated", resumed: "JARVIS resumed" },
  auth: {
    welcomeTitle: "Connect this device",
    welcomeText: "Open the one-time launch link printed in the JARVIS backend console. The link works once and expires after 5 minutes.",
    revoked: "This device was revoked or its link expired. Open a new launch link from the backend console.",
    pinSetupTitle: "Create a PIN",
    pinSetupText: "The PIN unlocks JARVIS, resumes after Emergency Stop and protects security settings. 4–12 digits.",
    pinLoginTitle: "Enter PIN",
    lockedTitle: "JARVIS is locked",
    pin: "PIN", pinRepeat: "Repeat PIN", pinMismatch: "PINs do not match", pinFormat: "PIN must be 4–12 digits",
    unlock: "Unlock", signIn: "Sign in", setPin: "Set PIN", lockNow: "Lock now", connecting: "Connecting this device…",
  },
  ws: { label: "Workspace", color: "Color", new: "New workspace", name: "Name", kind: "Type", pii: "Contains client personal data (CG-1 safeguards)", archive: "Archive", unarchive: "Restore", archived: "Archived", kinds: { personal: "Personal", company: "Company", brand: "Brand", project_group: "Project group" } },
  dash: { morning: "Good morning", afternoon: "Good afternoon", evening: "Good evening", night: "Good night", system: "System", version: "Version", uptime: "Uptime", activeProjects: "Active projects", today: "Today's priorities", overdue: "Overdue", upcoming: "Upcoming deadlines (7 days)", recent: "Recent activity", seeAll: "See all", empty: "Nothing here" },
  tasks: {
    title: "Tasks", new: "New task", edit: "Edit task", taskTitle: "Title", description: "Description", priority: "Priority", deadline: "Deadline", project: "Project", noProject: "No project", followUp: "Follow-up", status: "Status", reason: "Reason", move: "Move to…", deleteConfirm: "Delete this task?", empty: "No tasks yet", created: "Task created", updated: "Task updated", deleted: "Task deleted",
    views: { all: "All", today: "Today", overdue: "Overdue", waiting: "Waiting", blocked: "Blocked", upcoming: "Upcoming" },
    statuses: { inbox: "Inbox", planned: "Planned", in_progress: "In progress", waiting: "Waiting", needs_approval: "Needs approval", blocked: "Blocked", completed: "Completed", failed: "Failed", cancelled: "Cancelled" },
    priorities: { low: "Low", normal: "Normal", high: "High", urgent: "Urgent" },
  },
  projects: { title: "Projects", new: "New project", edit: "Edit project", name: "Name", description: "Description", status: "Status", openTasks: "open tasks", tasks: "Tasks", deleteConfirm: "Delete this project?", empty: "No projects yet", statuses: { active: "Active", paused: "Paused", done: "Done", archived: "Archived" } },
  audit: { auth_bootstrap: "Device paired", auth_session: "Sign-in", auth_unlock: "Unlock", auth_pin_set: "PIN set", auth_pin_change: "PIN changed", device_rename: "Device renamed", device_revoke: "Device revoked", settings_update: "Settings changed", kill_switch_on: "Emergency Stop on", kill_switch_off: "Emergency Stop off", workspace_create: "Workspace created", workspace_update: "Workspace changed", workspace_archive: "Workspace archived", workspace_unarchive: "Workspace restored", task_status: "Task status changed", task_delete: "Task deleted", secret_set: "Secret saved", secret_delete: "Secret deleted", denied: "denied" },
  activity: { title: "Activity", empty: "No activity yet" },
  settings: {
    title: "Settings", general: "General", displayName: "Your name", language: "Language", timezone: "Timezone", autoLock: "Auto-lock (minutes)",
    pin: "PIN", currentPin: "Current PIN", newPin: "New PIN", changePin: "Change PIN", pinChanged: "PIN changed",
    security: "Security", verify: "Verify audit log", verifyOk: "Audit log intact: {{count}} entries checked", verifyBroken: "Audit log broken at entry #{{id}}",
    devices: "Devices", thisDevice: "this device", rename: "Rename", revoke: "Revoke", revokeConfirm: "Revoke this device? It loses access immediately.", revokeSelf: "This is the device you are using now. You will be signed out.", revoked: "Revoked", lastSeen: "Last seen", addDeviceLater: "Adding a phone arrives in Phase 3M.",
    workspaces: "Workspaces",
  },
  errors: { unauthorized: "Session ended, sign in again", locked: "Locked", forbidden: "Not allowed", not_found: "Not found", validation_error: "Check the entered values", conflict: "Conflict", invalid_transition: "This status change is not allowed", invalid_pin: "Wrong PIN", pin_required: "PIN required", rate_limited: "Too many attempts, wait a minute", kill_switch_active: "Emergency Stop is active", workspace_required: "Choose a workspace", invalid_launch_code: "Launch link is invalid, used or expired", internal_error: "Internal error", network: "Network error: backend unreachable" },
};
export default en;
export type Dict = typeof en;
