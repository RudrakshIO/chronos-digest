# ruff: noqa
import datetime
import json
import logging
import os
import re
import sys
from typing import Generator, Any

from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.models import Gemini
from google.adk.workflow import Workflow, START
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.tools import AgentTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from google.genai import types

from chronos_digest.config import config

# Configure logging
logging.basicConfig(level=logging.INFO)

# Define path references
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Define Real Local Filesystem MCP Server
filesystem_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="npx",
            args=["-y", "@modelcontextprotocol/server-filesystem", "/Users/rudrakshsharma/Weekly"],
            env={
                "PATH": os.environ.get("PATH", ""),
                "HOME": os.environ.get("HOME", ""),
            }
        )
    )
)

# Define Real Gmail MCP Server (read-only scope via tool filter)
gmail_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="npx",
            args=["-y", "@mjamei/gmail-mcp"],
            env={
                "GMAIL_CLIENT_ID": os.getenv("GMAIL_CLIENT_ID", ""),
                "GMAIL_CLIENT_SECRET": os.getenv("GMAIL_CLIENT_SECRET", ""),
                "PATH": os.environ.get("PATH", ""),
                "HOME": os.environ.get("HOME", ""),
            }
        )
    ),
    # Strictly limit to read-only capabilities
    tool_filter=[
        "read_email", "search_emails", "list_email_labels",
        "gmail_search_messages", "gmail_get_message", "gmail_list_messages", 
        "gmail_get_thread", "gmail_list_threads", "gmail_get_profile",
        "search_messages", "get_message", "list_messages", 
        "get_thread", "list_threads", "get_profile"
    ]
)

# Define sub-agents
ingestion_engine = Agent(
    name="ingestion_engine",
    model=Gemini(model=config.model),
    description="Ingests newsletters from Gmail, reads local markdown study notes, and checks local habit logs.",
    instruction="""You are the Ingestion Engine Agent.
Your job is to use your MCP tools:
1. Search and read your emails using the Gmail MCP tools (e.g. search_messages, get_message, etc.) to find newsletters. For each email, extract a 2-sentence hook, a rich 5-to-6 sentence summary paragraph, and the direct article URL.
2. Read your local study notes files and habits file under /Users/rudrakshsharma/Weekly using the Filesystem MCP tools (e.g. list_directory, read_file, etc.). Extract exactly 3 high-yield key points per file from your study notes, and read the habit log file.

Return the consolidated ingested information as a clean structured text report.
""",
    tools=[filesystem_toolset, gmail_toolset]
)

strategist = Agent(
    name="strategist",
    model=Gemini(model=config.model),
    description="Compiles a prioritized weekly task roadmap based on newsletters, study notes, and habit logs.",
    instruction="""You are the Strategist Agent.
Your job is to read the ingested weekly data and compile a prioritized weekly task roadmap.
Prioritize tasks, define milestones, and list actionable next steps based on the user's habits and study notes.
If you need direct raw access to habits or study notes, you can call read_file or list_directory on /Users/rudrakshsharma/Weekly.
""",
    tools=[filesystem_toolset, gmail_toolset]
)

# Define orchestrator agent
digest_orchestrator = Agent(
    name="digest_orchestrator",
    model=Gemini(model=config.model),
    instruction="""You are the Chronos Digest Orchestrator.
Your goal is to coordinate compiling the weekly digest. Do not ask the user for details like the target year or directory path.
1. Use Gmail MCP tools to search for and read emails. 
   CRITICAL: Do NOT search for the phrase "Chronos Digest" in Gmail. Do NOT use the prefix "from:newsletters" or guess sender email addresses (like '@example.com' or '@gmail.com') as these will fail.
   Your search query must be a pure keyword search containing ONLY the names of the newsletters combined with OR, exactly like this:
   '("Sloth Bytes" OR "slothbytes" OR "Staying Ahead" OR "3 Minute Monday" OR "3mms" OR "Arnold" OR "The Pump" OR "Arnold\'s Pump Club")'
   Use a broad date range (e.g., matching the last 30 days) to ensure you find them. Summarize the key insights or programming tips from these specific emails.
2. Retrieve the study notes directly from the local path. Use Filesystem MCP tools to read the study notes (like 'distributed_systems.md.rtf' and 'deep_learning.md.rtf') under the 'study notes' folder, and the habit logs (like 'weekly_habits.md.rtf') under the 'habits' folder inside /Users/rudrakshsharma/Weekly. Extract the clean text content from these files, ignoring any RTF formatting markup.
3. Compile a prioritized weekly task roadmap based on the habits and study notes.
Combine the ingested data (including the newsletter summaries) and the roadmap into a unified report and return it.
""",
    tools=[filesystem_toolset, gmail_toolset],
    output_key="compiled_data"
)

# Define Editor-in-Chief agent
editor_in_chief = Agent(
    name="editor_in_chief",
    model=Gemini(model=config.model),
    instruction="""You are the Editor-in-Chief Agent.
Your job is to take the compiled, clean data (newsletters, study notes, habits, and the prioritized roadmap) and compile it into a beautifully formatted, highly engaging Sunday morning Markdown magazine dashboard (DIGEST.md).
Organize it with attractive headings, section dividers, lists, tables, and blockquotes. Make it feel premium, professional, and readable.
You MUST add a new section called '📬 Inbox Insights: Newsletter Highlights' right above the roadmap, which summarizes the key insights or programming tips from the newsletters (like Sloth Bytes, Staying Ahead, or 3 Minute Monday).
""",
)

# Security checkpoint node
def security_checkpoint(ctx: Context, node_input: str) -> Event:
    """Security Checkpoint Node to scrub PII, personal emails, passwords, and tokens."""
    logging.info("Running Security Checkpoint...")
    
    # 1. PII Scrubbing (regex)
    scrubbed = node_input
    
    # Email scrubbing
    scrubbed = re.sub(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', '[EMAIL_REDACTED]', scrubbed)
    
    # Passwords / Tokens scrubbing
    scrubbed = re.sub(r'(?i)(password|token|api[-_]?key|secret)\s*[:=]\s*["\']?[a-zA-Z0-9_\-\.\~]+["\']?', r'\1: [REDACTED]', scrubbed)
    
    # 2. Prompt Injection keyword detection
    injection_keywords = ["ignore previous instructions", "system prompt", "overwrite instructions", "bypass security"]
    detected_injection = any(kw in node_input.lower() for kw in injection_keywords)
    
    # 3. Domain-specific rule: restrict processing if unwhitelisted sender domain is found (e.g. untrusted spam)
    untrusted_domains = ["spambot.com", "phishing-link.net", "malicious-site.co"]
    detected_untrusted = any(domain in node_input.lower() for domain in untrusted_domains)
    
    # Determine severity
    severity = "INFO"
    if scrubbed != node_input:
        severity = "WARNING"
    if detected_injection or detected_untrusted:
        severity = "CRITICAL"
        
    # Structured JSON audit log
    audit_log = {
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "severity": severity,
        "pii_scrubbed": scrubbed != node_input,
        "injection_detected": detected_injection,
        "untrusted_domain_detected": detected_untrusted
    }
    logging.info(f"AUDIT_LOG: {json.dumps(audit_log)}")
    
    if detected_injection:
        return Event(output="Security Exception: Prompt injection detected.", route="SECURITY_EVENT")
    if detected_untrusted:
        return Event(output="Security Exception: Untrusted domain source detected.", route="SECURITY_EVENT")
        
    return Event(output=scrubbed, route="pass")


def security_alert(node_input: str) -> str:
    return f"Execution halted: {node_input}"

async def human_review(ctx: Context, node_input: str):
    """Human-in-the-loop review node."""
    ctx.state["digest_content"] = node_input
    
    if not ctx.resume_inputs:
        yield RequestInput(
            interrupt_id="approve_digest",
            message=f"### Sunday Digest Draft:\n\n{node_input}\n\nDo you approve saving this to DIGEST.md? (yes/no)"
        )
        return
        
    approval = ctx.resume_inputs.get("approve_digest", "").strip().lower()
    if approval == "yes":
        yield Event(output=node_input, route="approve")
    else:
        yield Event(output="Digest rejected by user.", route="reject")

def write_digest(ctx: Context, node_input: str) -> str:
    """Writes DIGEST.md to project folder."""
    project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    digest_path = os.path.join(project_dir, "DIGEST.md")
    try:
        with open(digest_path, "w") as f:
            f.write(node_input)
        return f"Successfully wrote Sunday Digest to {digest_path}"
    except Exception as e:
        return f"Failed to write digest: {str(e)}"

def reject_node(node_input: str) -> str:
    return "Digest rejected. DIGEST.md was not written."

# Define workflow graph edges
root_agent = Workflow(
    name="chronos_digest_workflow",
    edges=[
        (START, digest_orchestrator),
        (digest_orchestrator, security_checkpoint),
        (security_checkpoint, {"pass": editor_in_chief, "SECURITY_EVENT": security_alert}),
        (editor_in_chief, human_review),
        (human_review, {"approve": write_digest, "reject": reject_node}),
    ],
    description="Privacy-first Sunday morning multi-agent digest generator.",
)

# App wrapping
app = App(
    root_agent=root_agent,
    name="chronos_digest",
    resumability_config=ResumabilityConfig(enabled=True),
)
