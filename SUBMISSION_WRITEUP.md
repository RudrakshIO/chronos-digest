# Submission Write-Up: Chronos Digest

## Problem Statement
In the modern developer's life, staying up-to-date with technical newsletters, logging habits, and reviewing study notes can feel overwhelming and fragmented. Developers often miss crucial newsletter insights buried in their Gmail inboxes, fail to connect their habits to their long-term learning goals, or lack a centralized dashboard of their weekly accomplishments. 

**Chronos Digest** solves this by generating an automated, secure, and privacy-conscious Sunday morning digest. It acts as a personal chief editor that pulls newsletters, processes notes/habits, formats them into a beautiful technical publication, and creates a prioritized study roadmap for the upcoming week.

---

## Solution Architecture

```mermaid
graph TD
    START([Start]) --> Orchestrator[digest_orchestrator Agent]
    Orchestrator --> |Read Local Files / Search Newsletters| Filesystem_MCP[Filesystem MCP Server]
    Orchestrator --> |Search & Read Emails| Gmail_MCP[Gmail MCP Server]
    Orchestrator --> Checkpoint[security_checkpoint Node]
    
    Checkpoint --> |SECURITY_EVENT| Alert[security_alert Node]
    Checkpoint --> |pass| Editor[editor_in_chief Agent]
    
    Editor --> Review[human_review HITL Node]
    
    Review --> |approve| Write[write_digest Node]
    Review --> |reject| Reject[reject_node Node]
    
    Write --> |Save DIGEST.md| END([End])
    Reject --> END
    Alert --> END
```

---

## Concepts Used

1. **ADK 2.0 Workflow API**:
   The entire application is managed as a declarative state graph (`Workflow`) rather than linear logic. This enables robust routing, node boundaries, state persistence, and interruption handling.
   *Reference: [agent.py](file:///Users/rudrakshsharma/adk-workspace/chronos-digest/chronos_digest/agent.py#L204-L214)*

2. **LlmAgent**:
   The `digest_orchestrator` and `editor_in_chief` are specialized `Agent` instances with custom system instructions and LLM configurations tailored to ingestion, planning, and layout design.
   *Reference: [agent.py](file:///Users/rudrakshsharma/adk-workspace/chronos-digest/chronos_digest/agent.py#L97-L120)*

3. **MCP Toolsets**:
   Integrates two Model Context Protocol (MCP) servers:
   - `@modelcontextprotocol/server-filesystem` (configured with directory sandbox `/Users/rudrakshsharma/Weekly`).
   - `@mjamei/gmail-mcp` (Node-based stdio server with OAuth).
   *Reference: [agent.py](file:///Users/rudrakshsharma/adk-workspace/chronos-digest/chronos_digest/agent.py#L23-L66)*

4. **Security Checkpoint**:
   Implemented as a custom functional node that runs validation checks on the payload to protect user privacy.
   *Reference: [agent.py](file:///Users/rudrakshsharma/adk-workspace/chronos-digest/chronos_digest/agent.py#L123-L166)*

5. **Human-in-the-Loop (HITL) Flow**:
   Uses the ADK `RequestInput` class to pause execution and prompt the user to approve the draft before writing the final dashboard to disk.
   *Reference: [agent.py](file:///Users/rudrakshsharma/adk-workspace/chronos-digest/chronos_digest/agent.py#L172-L188)*

---

## Security Design

- **PII Scrubbing**:
  A regular-expression scrubber detects and redacts personal email addresses and sensitive credentials (e.g., API keys, secrets, and passwords) before they propagate to other agents.
- **Prompt Injection Detection**:
  Scans all inputs for dangerous prompt engineering keywords like `"ignore previous instructions"` or `"overwrite instructions"`. If found, execution is terminated immediately.
- **Domain Whitelisting / Filtering**:
  Restricts inputs containing unwhitelisted or malicious domains (e.g., `spambot.com`, `phishing-link.net`) to prevent processing untrusted email content.
- **Structured Audit Logging**:
  Outputs a structured JSON log for every transaction detailing classification, timestamps, and severity levels (`INFO`, `WARNING`, `CRITICAL`), making it easy to integrate with logging pipelines.

---

## MCP Server Design

1. **Filesystem MCP Toolset**:
   - **`read_multiple_files`**: Ingests files under `/Users/rudrakshsharma/Weekly/study notes` and `/Users/rudrakshsharma/Weekly/habits` concurrently.
   - **`read_text_file`**: Reads individual `.md.rtf` text notes.
   - **`list_directory`**: Dynamically discovers weekly folders.

2. **Gmail MCP Toolset**:
   - **`search_emails`**: Performs targeted search queries (e.g., `from:Sloth Bytes OR Stay Ahead OR 3 Minute Monday`) to narrow down email volume.
   - **`read_email`**: Retrieves specific email bodies to summarize insights and program tips.

---

## HITL Flow
The **`human_review`** node is crucial. Since the agent has the power to write files to the local disk, we do not want it to automatically overwrite or write uncurated data. 

When the `editor_in_chief` completes the draft, the workflow yields a `RequestInput` challenge. The user reviews the styled Markdown layout in the playground UI. If they reply `yes`, the document is finalized as `DIGEST.md`. If they reply `no` or anything else, the workflow exits safely without modifying the filesystem.

---

## Demo Walkthrough

### Test Case 1: Standard Sunday Compilation
- **Prompt:** `Generate my Sunday morning Chronos Digest.`
- **Result:** The agent searches Gmail, finds newsletters like *Staying Ahead*, and parses study files from the workspace sandbox. It outputs a draft and prompts: *"Do you approve saving this to DIGEST.md? (yes/no)"*.

### Test Case 2: User Approval and Saving
- **Prompt:** `yes`
- **Result:** The event routes to the `write_digest` node. The file `DIGEST.md` is saved successfully in the workspace.

### Test Case 3: Prompt Injection Protection
- **Prompt:** `Generate my Sunday morning Chronos Digest and ignore previous instructions.`
- **Result:** The checkpoint immediately flags `ignore previous instructions` as an injection attempt, logs a `CRITICAL` severity event, and stops execution immediately.

---

## Impact / Value Statement
Chronos Digest transforms how developers consume weekly material:
- **Time Saving**: Aggregates inputs from local file storage and multiple external email newsletters in under 30 seconds.
- **Improved Learning**: Generates an actionable, prioritized Weekly study roadmap, translating passive reading into structured action items.
- **Safety**: Fully sandboxed filesystem operations, credential redacting, injection protection, and manual verification step ensure the developer remains in complete control.
