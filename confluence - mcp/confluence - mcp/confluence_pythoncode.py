import os
from pathlib import Path
from dotenv import load_dotenv

# This finds the directory where the script lives, ensuring .env is found
env_path = Path(__file__).parent / '.env'
load_dotenv(dotenv_path=env_path)

import os
import sys
import warnings
import asyncio
from typing import Any, Optional
from mcp.server import Server
from mcp.types import Tool, TextContent
from atlassian import Confluence
import urllib3

# Suppress SSL warnings when SSL verification is disabled
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Initialize MCP server
mcp_server = Server("confluence-server")

# Confluence connection will be initialized when credentials are provided
confluence_client: Optional[Confluence] = None

def init_confluence(url: str, username: str, api_token: str, verify_ssl: bool = False):
    """Initialize Confluence client with credentials"""
    global confluence_client
    try:
        confluence_client = Confluence(
            url=url,
            username=username,
            password=api_token,
            cloud=True,
            verify_ssl=verify_ssl
        )
        # Test connection with a simple API call
        confluence_client.get_all_spaces(limit=1)
    except Exception as e:
        sys.stderr.write(f"Warning: Failed to initialize Confluence client: {e}\n")
        sys.stderr.flush()
        confluence_client = None

@mcp_server.list_tools()
async def list_tools() -> list[Tool]:
    """List available Confluence tools"""
    return [
        Tool(
            name="confluence_search",
            description="Search for Confluence pages by text query",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query to find Confluence pages"},
                    "space_key": {"type": "string", "description": "Optional: Confluence space key to limit search"},
                    "limit": {"type": "integer", "description": "Maximum number of results (default: 10)", "default": 10}
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="confluence_get_page",
            description="Get content of a specific Confluence page by ID or title",
            inputSchema={
                "type": "object",
                "properties": {
                    "page_id": {"type": "string", "description": "Confluence page ID"},
                    "title": {"type": "string", "description": "Page title (alternative to page_id)"},
                    "space_key": {"type": "string", "description": "Space key (required when using title)"},
                    "expand": {"type": "string", "description": "What to expand (body.storage, version, etc.)", "default": "body.storage,version"}
                }
            }
        ),
        Tool(
            name="confluence_list_spaces",
            description="List all available Confluence spaces",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "Maximum number of spaces to return", "default": 25}
                }
            }
        ),
        Tool(
            name="confluence_get_space_pages",
            description="Get all pages in a specific Confluence space",
            inputSchema={
                "type": "object",
                "properties": {
                    "space_key": {"type": "string", "description": "Confluence space key"},
                    "limit": {"type": "integer", "description": "Maximum number of pages to return", "default": 50}
                },
                "required": ["space_key"]
            }
        )
    ]

@mcp_server.call_tool()
async def call_tool(name: str, arguments: Any) -> list[TextContent]:
    """Execute Confluence tool calls"""
    if not confluence_client:
        return [TextContent(type="text", text="Error: Confluence client not initialized. Please set environment variables.")]

    try:
        if name == "confluence_search":
            query = arguments.get("query")
            space_key = arguments.get("space_key")
            limit = arguments.get("limit", 10)

            # Search both title and page content (text). This matches pages where
            # either the title or the body contains the query string.
            cql_parts = [f'(title ~ "{query}" OR text ~ "{query}")', 'type=page']
            if space_key:
                cql_parts.append(f'space = "{space_key}"')
            cql = ' and '.join(cql_parts)

            results = confluence_client.cql(cql, limit=limit)
            return [TextContent(type="text", text=str(results))]

        elif name == "confluence_list_spaces":
            limit = arguments.get("limit", 25)
            spaces = confluence_client.get_all_spaces(limit=limit)
            return [TextContent(type="text", text=str(spaces))]
        
        elif name == "confluence_get_page":
            page_id = arguments.get("page_id")
            title = arguments.get("title")
            space_key = arguments.get("space_key")
            expand = arguments.get("expand", "body.storage,version")
            
            if page_id:
                result = confluence_client.get_page_by_id(page_id, expand=expand)
            elif title and space_key:
                result = confluence_client.get_page_by_title(space_key, title, expand=expand)
            else:
                return [TextContent(type="text", text="Error: Must provide page_id OR (title and space_key)")]
                
            return [TextContent(type="text", text=str(result))]
        elif name == "confluence_get_space_pages":        
            space_key = arguments.get("space_key")
            limit = arguments.get("limit", 50)
            if not space_key:
                return [TextContent(type="text", text="Error: space_key is required for confluence_get_space_pages")]
            pages = confluence_client.get_all_pages_from_space(space_key, limit=limit)
            return [TextContent(type="text", text=str(pages))]
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
    except Exception as e:
        return [TextContent(type="text", text=f"Error executing {name}: {str(e)}")]

async def run_server():
    """Run the Confluence MCP server"""
    url = os.getenv("CONFLUENCE_URL")
    username = os.getenv("CONFLUENCE_USERNAME")
    api_token = os.getenv("CONFLUENCE_API_TOKEN")
    verify_ssl = os.getenv("CONFLUENCE_VERIFY_SSL", "false").lower() == "true"

    if url and username and api_token:
        init_confluence(url, username, api_token, verify_ssl)
        if confluence_client:
            sys.stderr.write("✅ Confluence client initialized successfully\n")
        else:
            sys.stderr.write("❌ Failed to initialize Confluence client\n")
    else:
        sys.stderr.write("⚠️ Confluence credentials not found in environment variables\n")

    from mcp.server.stdio import stdio_server
    async with stdio_server() as (read_stream, write_stream):
        await mcp_server.run(read_stream, write_stream, mcp_server.create_initialization_options())

if __name__ == "__main__":
    import asyncio
    asyncio.run(run_server())