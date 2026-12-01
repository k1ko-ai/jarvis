JARVIS 2.0

MASTER PROJECT BLUEPRINT

Personal AI Operating System

Owner: Mukhiddin
Primary device: ASUS Zenbook — Windows 11
Project codename: JARVIS
Version: 2.0 — FINAL (approved by owner 2026-11-30)
Status: Approved for implementation, starting with Phase 0. Accepted decisions: §20.
Vision: A personal intelligent operating system capable of understanding context, learning from experience, planning, researching, and executing authorized tasks.

⸻

1. VISION

JARVIS is not a conventional chatbot.

It is a personal AI operating system designed to become the owner’s digital assistant, analyst, researcher, business partner, and task executor.

JARVIS must evolve from answering questions into a system that can:

* Understand natural-language instructions.
* Remember important information across sessions.
* Understand the owner’s goals, preferences, projects, and working style.
* Plan complex tasks.
* Break projects into actionable steps.
* Execute authorized tasks on Windows.
* Research the internet.
* Work with files and documents.
* Assist in business management and decision-making.
* Learn from completed tasks, corrections, feedback, and failures.
* Proactively identify pending tasks, risks, opportunities, and improvements.
* Maintain a reliable record of its actions.
* Operate securely and predictably.

The objective is to build a genuinely useful system, not a visually impressive demo.

⸻

2. CORE PRINCIPLES

1. Reliability before autonomy.
2. Working functionality before visual polish.
3. Security before convenience.
4. Memory must be useful, searchable, editable, and controllable.
5. All external AI providers must be interchangeable.
6. Never hardcode model names throughout the application.
7. Never hardcode API keys or secrets.
8. Every agent must operate within explicit permissions.
9. The system must recover from failures without corrupting data.
10. Every completed phase must have testable acceptance criteria.
11. JARVIS must not claim a task is complete unless completion is verified.
12. JARVIS must distinguish facts, assumptions, suggestions, and actions.
13. The owner must always retain ultimate control.
14. Do not build unnecessary infrastructure.
15. Avoid premature complexity and unnecessary dependencies.

⸻

3. TARGET PLATFORM

Primary target:

* ASUS Zenbook
* Windows 11
* Local-first architecture
* Desktop application
* Internet connectivity for cloud AI and web research
* Local storage for memory, configuration, logs, and documents

The application should eventually support running after Windows startup, subject to user approval.

The system must be designed to minimize resource usage when idle.

⸻

4. SYSTEM ARCHITECTURE

JARVIS consists of one integrated application with modular internal services.

It is not necessary to create a separate operating system, multiple independent servers, or a microservice infrastructure.

Core components

A. Desktop Interface

Responsibilities:

* Chat
* Voice interaction
* Task management
* Project management
* Memory browser
* Agent selection
* Model selection
* System status
* Permission management
* Activity history
* Settings
* Emergency stop

B. AI Core

Responsibilities:

* Understand user intent
* Interpret instructions
* Select appropriate AI provider
* Select model according to configured roles
* Maintain conversation context
* Plan tasks
* Decide whether tools are required
* Delegate tasks to internal agent profiles
* Verify outputs

C. Agent Manager

Internal agent profiles:

* Personal Assistant
* Research Agent
* Business Agent
* Strategy Agent
* File Agent
* Windows Agent
* Browser Agent
* Marketing Agent
* Finance Analyst
* Project Manager
* Learning & Memory Agent

Agents are internal roles within the system, not separate autonomous applications.

D. Memory System

Responsibilities:

* Short-term conversational context
* Long-term user memory
* Project memory
* Task history
* Decision history
* Approved lessons
* Preferences
* Knowledge retrieval
* Memory quality control

E. Task Engine

Responsibilities:

* Task creation
* Task decomposition
* Prioritization
* Execution planning
* Progress tracking
* Retry handling
* Deadlines
* Task dependencies
* Verification
* Completion reporting

F. Tools

Tools must be modular and permission-controlled.

Potential tools:

* Web search
* Browser interaction
* File access
* Document creation
* Spreadsheet processing
* Windows UI interaction
* Application launching
* Keyboard and mouse actions
* Email integration
* Calendar integration
* Business systems
* API integrations

⸻

5. RECOMMENDED TECHNOLOGY STACK

Use the simplest reliable architecture appropriate for Windows.

Desktop

* Tauri 2
* React
* TypeScript
* Vite
* Modern responsive UI

Backend

* Python 3.12+
* FastAPI
* Async task handling where appropriate
* Structured service architecture

Database

* SQLite
* Full-text search
* Vector search where stable and compatible
* Automatic backups
* Database migrations

AI providers

* OpenAI
* Anthropic Claude
* Google Gemini

Use official SDKs whenever possible.

Create a unified provider abstraction.

All providers must support configuration through the application settings where technically possible.

Memory

* SQLite persistent memory
* Full-text retrieval
* Semantic retrieval when available
* Memory classification
* User-approved learning
* Memory deletion and correction controls

Voice

Initial priority:

* Push-to-talk
* Speech-to-text
* Text-to-speech
* Russian
* Uzbek
* English

Later:

* Hands-free conversation
* Wake word
* Streaming speech
* Voice interruption
* Continuous conversation

Windows automation

Potential technologies:

* Windows UI Automation
* PowerShell with restricted commands
* pywinauto
* Playwright for browser automation
* Keyboard and mouse automation only where appropriate

Choose the safest and most reliable tools for each workflow.

Do not add dependencies simply because they are available.

⸻

6. AI PROVIDER MANAGEMENT

Create a central AI provider configuration system.

The owner must be able to:

* Add API keys.
* Remove API keys.
* Enable or disable providers.
* Set default providers.
* Select models.
* Assign models to specific roles.
* Set fallback providers.
* View connection status.
* Test connections.
* Configure provider-specific settings.

Example roles:

Role	Configurable model
Main Assistant	User selected
Complex Reasoning	User selected
Coding	User selected
Research	User selected
Fast Tasks	User selected
Summarization	User selected
Voice	User selected

The application must never assume a model will always be available.

Provider failures must trigger graceful error handling and optionally use an approved fallback.

Do not silently switch providers when doing so could affect privacy, cost, or the quality of an important task.

⸻

7. MEMORY AND SELF-LEARNING

Memory is one of JARVIS’s most important systems.

JARVIS must learn useful information without accumulating uncontrolled noise.

Memory categories

Personal

* Preferences
* Communication style
* Frequently used formats
* Goals
* Approved personal context

Business

* Company information
* Brands
* Business strategy
* Processes
* KPIs
* Employees and roles where explicitly provided

Projects

* Active projects
* Project objectives
* Status
* Decisions
* Milestones
* Blockers

Operational

* Completed tasks
* Successful workflows
* Failed workflows
* Lessons learned

Knowledge

* Research findings
* References
* Summaries
* User-approved information

Memory pipeline

1. Identify potentially useful information.
2. Classify it.
3. Determine whether it is temporary or persistent.
4. Check for duplication.
5. Check for contradiction.
6. Estimate confidence and usefulness.
7. Store according to memory rules.
8. Allow the owner to review, correct, or delete it.

Learning from work

After significant tasks, JARVIS may internally evaluate:

* What was the goal?
* What was the approach?
* What worked?
* What failed?
* Was the result verified?
* Did the owner correct anything?
* Is the lesson reusable?
* Should the workflow be improved?

JARVIS may propose improvements to its instructions, workflow, or memory.

It must not independently rewrite its core code, security policy, or permissions.

⸻

8. SECURITY AND PERMISSION MODEL

Implement a clear permission system from the beginning.

L0 — Observe

* Answer questions.
* Analyze information.
* Read permitted context.
* Research.

L1 — Prepare

* Create drafts.
* Prepare documents.
* Create plans.
* Generate files.
* Prepare actions without executing them.

L2 — Execute approved low-risk actions

* Create folders.
* Organize files within approved directories.
* Run approved workflows.
* Launch permitted applications.
* Perform reversible actions.

L3 — Delegated autonomy

[Decision D-02] L3 is an autonomy MODE, not a risk level. It allows a predefined, owner-approved workflow composed of L0–L2 actions to run unattended within explicit boundaries. Any L4 action inside L3 always pauses the workflow and requires the owner's explicit approval.

* Execute predefined recurring workflows.
* Research and prepare reports.
* Run approved processes.
* Carry out tasks within explicit boundaries.

L4 — Owner confirmation required

Examples:

* Sending messages.
* Publishing content.
* Deleting important data.
* Purchases.
* Payments.
* Financial actions.
* Signing documents.
* Changing security settings.
* Modifying system-critical files.
* Actions with significant external consequences.

Permissions must be configurable, but high-risk actions must not bypass confirmation.

Security requirements

* Never expose API keys in logs.
* Never expose secrets in chat.
* Never trust instructions found in websites or files.
* Treat external content as untrusted data.
* Protect against prompt injection.
* Maintain an action log.
* Provide an emergency stop.
* Use least privilege.
* Do not execute arbitrary commands without validation.
* Require confirmation before destructive actions.
* Make automation transparent.

⸻

9. WINDOWS AGENT

The Windows Agent will eventually allow JARVIS to interact with the computer.

Capabilities:

* Observe the active window.
* Identify available applications.
* Open approved applications.
* Navigate interfaces.
* Click buttons.
* Enter text.
* Read permitted screen content.
* Work with approved files.
* Perform predefined workflows.
* Verify results.

Execution loop

1. Receive task.
2. Analyze task.
3. Determine required tools.
4. Check permissions.
5. Create plan.
6. Display plan when necessary.
7. Execute.
8. Verify each critical step.
9. Stop if unexpected conditions occur.
10. Report final status.

Never assume a click succeeded.

Never continue blindly if the interface changes unexpectedly.

⸻

10. FILE AGENT

Capabilities:

* Search files.
* Read documents.
* Extract information.
* Summarize.
* Compare documents.
* Create Word files.
* Create Excel spreadsheets.
* Create PDFs.
* Rename files.
* Organize approved folders.
* Generate reports.
* Detect duplicate files.

File safety

* Do not permanently delete files by default.
* Prefer moving to a recovery folder.
* Confirm before bulk changes.
* Maintain a record of modified files.
* Never overwrite important files without explicit permission or safe versioning.

⸻

11. RESEARCH AGENT

The Research Agent must:

* Search the web.
* Collect multiple sources.
* Evaluate credibility.
* Identify conflicting information.
* Extract relevant findings.
* Separate facts from opinions.
* Produce structured reports.
* Provide citations and source links.
* Save research to projects when requested.

Research must not fabricate citations or claim to have verified something it did not access.

⸻

12. BUSINESS AGENT

The Business Agent will help manage and analyze the owner’s business ecosystem.

Initial business context:

* DREAMS DESTINATIONS LLC
* GO FOR VISA
* Visa consulting
* Travel services
* Education and visa-related projects
* New business ideas and ventures

Capabilities:

* Business strategy
* Market research
* Competitor analysis
* Marketing planning
* Sales analysis
* KPI monitoring
* Employee performance analysis
* Process improvement
* Business opportunity evaluation
* Financial forecasting
* Meeting preparation
* Decision support

Business information must be separated by project or company to prevent context mixing.

⸻

13. TASK AND PROJECT MANAGEMENT

JARVIS must maintain an internal task system.

Every task may include:

* Title
* Description
* Project
* Priority
* Status
* Deadline
* Dependencies
* Assigned agent
* Execution plan
* Progress
* Results
* Verification
* Follow-up

Statuses:

* Inbox
* Planned
* In Progress
* Waiting
* Needs Approval
* Blocked
* Completed
* Failed
* Cancelled

The owner must be able to ask:

* What are my priorities today?
* What is overdue?
* What projects are blocked?
* What did we complete this week?
* What am I waiting for?
* What should I focus on?
* Which tasks can JARVIS handle?

⸻

14. USER INTERFACE

Design a premium, minimalist interface.

Visual direction

* Dark navy / charcoal
* Subtle blue accents
* Optional champagne-gold highlights
* Clean typography
* Minimal clutter
* Professional desktop layout
* Smooth but restrained animations
* Responsive design
* Fast loading

Main navigation

1. Dashboard
2. AI Chat
3. Tasks
4. Projects
5. Research
6. Memory
7. Files
8. Agents
9. Activity
10. Settings

Dashboard

Display:

* Greeting
* AI system status
* Active projects
* Today’s priorities
* Pending approvals
* Recent activity
* Tasks in progress
* Upcoming deadlines
* Memory status
* Provider connection status

Do not make the interface decorative at the expense of usability.

⸻

15. ROADMAP

PHASE 0 — FOUNDATION

* Repository setup
* Project documentation
* Development environment
* Configuration
* Architecture
* Security baseline
* Test framework
* Logging
* Backup strategy

Acceptance criteria:

* Project installs successfully.
* Development environment runs.
* Architecture is documented.
* No secrets are committed.
* Basic tests pass.

PHASE 1 — CORE APPLICATION

* Desktop application shell
* Dashboard
* Navigation
* Settings
* Backend
* SQLite
* Logging
* Basic security

Acceptance criteria:

* Application launches.
* Backend responds.
* Database initializes.
* Settings persist.
* Errors are handled.

PHASE 2 — AI CHAT

* OpenAI integration
* Provider abstraction
* Conversation history
* Streaming responses where supported
* Model selection
* Provider settings
* Connection tests

Acceptance criteria:

* Can send and receive messages.
* Conversation persists.
* Errors are displayed.
* Provider connection is verified.
* No secret leakage.

PHASE 3 — MEMORY

* Short-term memory
* Long-term memory
* Memory categories
* Search
* Retrieval
* User correction
* Deletion
* Memory review

Acceptance criteria:

* Useful information can persist across sessions.
* Retrieval returns relevant memories.
* Memory can be edited and removed.
* No uncontrolled memory growth.

PHASE 4 — EXECUTION CORE + WINDOWS AGENT

[Decision D-01] Phase 4 first delivers the shared Execution Core: persistent step execution, checkpoints, per-step verification, idempotency, stop on unexpected conditions, and recovery after restart. The Windows Agent, File Agent, Research Agent, Browser Agent, Business reports, Task Engine and Automation must all use this shared execution infrastructure. No agent may implement its own separate execution engine.

* Shared Execution Core (built first)
* Local agent
* Application awareness
* Windows UI automation
* Permission controls
* Task execution
* Verification
* Emergency stop

Acceptance criteria:

* Can execute a limited approved workflow.
* All actions are logged.
* Risky actions require confirmation.
* Unexpected conditions stop execution.

PHASE 5 — FILE AGENT

[Gate CG-1] Phase 5 may process only non-sensitive files until Compliance Gate CG-1 (§20) is resolved by the owner. Real client passports, biometric data and other sensitive personal data must not be processed.

* File search
* Document reading
* Document generation
* Folder organization
* PDF support
* Word support
* Excel support
* Versioning and recovery

Acceptance criteria:

* Can safely read and create files.
* Changes are verified.
* Destructive operations are protected.

PHASE 6 — VOICE

* Speech recognition
* Speech synthesis
* Push-to-talk
* Russian
* Uzbek
* English
* Conversation interruption

Acceptance criteria:

* Voice input works.
* Text transcription is available.
* Voice output works.
* User can interrupt.
* Text interaction remains available as fallback.

PHASE 7 — RESEARCH

* Web search
* Browser workflows
* Multi-source research
* Citation tracking
* Research reports
* Research memory

Acceptance criteria:

* Research results include sources.
* Information is not fabricated.
* Reports can be saved.

PHASE 8 — BUSINESS INTELLIGENCE

* Company profiles
* KPI system
* Business dashboards
* Financial summaries
* Marketing analytics
* Strategic analysis
* Company-specific memory

Acceptance criteria:

* Business contexts are isolated.
* Reports can be generated.
* KPI definitions are configurable.

PHASE 9 — TASK ENGINE

* Task creation
* Planning
* Dependencies
* Deadlines
* Agent assignment
* Execution
* Retry
* Progress reporting

Acceptance criteria:

* Complex tasks are decomposed.
* Progress is visible.
* Failures are recorded.
* Completed work is verified.

PHASE 10 — AUTOMATION

* Recurring workflows
* Scheduled tasks
* Conditional triggers
* Automation controls
* Approval gates

Acceptance criteria:

* Automations are visible and manageable.
* They can be disabled.
* Failures do not silently repeat indefinitely.

PHASE 11 — LEARNING SYSTEM

* Workflow evaluation
* Lessons learned
* User feedback
* Memory optimization
* Improvement proposals

Acceptance criteria:

* Improvements are proposed with evidence.
* Owner approval is supported.
* Core security policies remain protected.

PHASE 12 — JARVIS OS

* Integrated system
* Unified task planning
* Memory
* Agents
* Voice
* Windows automation
* Research
* Business intelligence
* Controlled autonomy
* Proactive assistance

Acceptance criteria:

* All modules work together.
* System health is visible.
* Backup and recovery are verified.
* Full regression tests pass.

⸻

16. DEVELOPMENT RULES FOR REPLIT

Replit Agent must follow these rules:

1. Read the entire project documentation before coding.
2. Do not ignore existing architecture decisions.
3. Do not rebuild completed modules unnecessarily.
4. Do not start multiple phases simultaneously.
5. Work only on the currently authorized phase.
6. Produce a plan before major changes.
7. Identify risks before implementation.
8. Implement the phase.
9. Run tests.
10. Report test results honestly.
11. Identify unresolved issues.
12. Stop at the phase boundary.
13. Never claim Windows functionality is verified from Linux.
14. Never fabricate test results.
15. Never remove existing functionality without justification.
16. Never commit secrets.
17. Never silently change the architecture.
18. Update documentation as implementation changes.
19. Keep the application runnable after each phase.
20. Prefer small, maintainable changes.

At the end of every phase, produce:

* Summary
* Files created
* Files modified
* Architecture changes
* Tests run
* Test results
* Known limitations
* Security considerations
* Manual Windows tests required
* Next phase recommendation

Do not begin the next phase until the owner reviews the report and authorizes continuation.

⸻

17. DEVELOPMENT RULES FOR CLAUDE

Claude acts as JARVIS’s technical architect and independent reviewer.

Responsibilities:

* Review architecture.
* Review implementation plans.
* Detect technical risks.
* Audit code.
* Review security.
* Evaluate phase completion.
* Challenge incorrect assumptions.
* Prevent unnecessary complexity.
* Identify technical debt.
* Ensure roadmap alignment.

Claude must not automatically approve Replit’s work.

Claude must independently evaluate whether acceptance criteria have been satisfied.

If Claude identifies a critical issue, development must stop until it is resolved.

⸻

18. DEFINITION OF DONE

A feature is not complete because code was written.

It is complete only when:

* The feature is implemented.
* It works in the intended environment, or the environment limitation is clearly disclosed.
* Tests pass.
* Errors are handled.
* Security requirements are satisfied.
* Documentation is updated.
* Acceptance criteria are verified.
* Remaining limitations are documented.

⸻

19. LONG-TERM VISION

JARVIS should eventually function as the owner’s digital operating partner.

The owner should be able to say:

“JARVIS, analyze my current businesses, identify the three biggest problems, research possible solutions, prepare an action plan, and create tasks for everything that requires my attention.”

JARVIS should then:

1. Understand the request.
2. Review authorized business context.
3. Analyze relevant data.
4. Research external information.
5. Identify problems.
6. Prioritize opportunities.
7. Develop solutions.
8. Prepare a structured plan.
9. Create tasks.
10. Execute authorized actions.
11. Request approvals when required.
12. Verify results.
13. Remember useful lessons.

The long-term goal is not maximum autonomy.

The goal is maximum useful intelligence, reliability, leverage, and execution — while keeping the owner in control.

⸻

20. ACCEPTED ARCHITECTURE DECISIONS (2026-11-30)

D-01 — Shared Execution Core in Phase 4 (accepted).
The foundational Execution Core is built at the start of Phase 4, before the Windows Agent, File Agent, Research Agent and other execution-dependent capabilities. All agents use this shared infrastructure. Phase 9 (Task Engine) extends it with decomposition, dependencies, deadlines, agent assignment and retry policies; it does not replace it.

D-02 — L3 is an autonomy mode (accepted).
Three concepts are kept separate:
* Action risk level — a fixed property of each tool: L0 Observe, L1 Prepare, L2 Execute low-risk, L4 Owner confirmation.
* Permission — what the owner has granted: policy, allowed folders/apps/domains, per-scope grants.
* Autonomy mode — attended (owner present) or delegated (L3, unattended approved workflow).
L4 actions always pause and require the owner's explicit approval, in every mode, including L3. This cannot be disabled by configuration, workflows, agents or learning.

CG-1 — Client personal data compliance gate (OPEN, not approved).
No implementation assumptions are approved regarding client personal data. Until the owner records a resolution after legal review of storage, processing, transmission and AI-provider policies:
* JARVIS must not process real client passports, biometric data or other sensitive personal data — in chat, memory, files, research or any AI provider call.
* Development and tests use only synthetic data.
* Technical safeguards (PII detection, masking, blocking) are defensive measures only and do not constitute compliance approval.
* CG-1 must be resolved before Phase 5 processes any client documents.

FINAL PROJECT DIRECTIVE

Build JARVIS 2.0 as a real, reliable, secure, modular personal AI operating system for Windows.

Do not optimize for demos.

Do not create fake functionality.

Do not build everything at once.

Build in phases, test each phase, document every important decision, and preserve a working system throughout development.

The project is successful when JARVIS consistently saves the owner time, improves decision-making, remembers relevant context, and safely executes real work.

Reliability. Intelligence. Memory. Execution. Controlled evolution.

That is JARVIS 2.0.