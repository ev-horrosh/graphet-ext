"""Entry point for ``python -m email_edge_flow``."""

from email_edge_flow.run import main

import asyncio

if __name__ == "__main__":
    asyncio.run(main())
