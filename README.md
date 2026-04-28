# Arena MCP Servers

Hosted MCP servers for testing remote MCP support in Arena's OfficeQA competition.

## Servers

### calculator-server (No Auth)
- **Tool**: `calculate` — safe math expression evaluator
- **Transport**: streamable-http
- **Auth**: None

### treasury-server (With Auth)
- **Tools**: `parse_markdown_table`, `calculate`, `extract_numbers`, `find_table_value`, `format_answer`
- **Transport**: streamable-http
- **Auth**: `x-api-key` header required

## Deployment

Both servers are deployed on Render (free tier) with automatic HTTPS.
