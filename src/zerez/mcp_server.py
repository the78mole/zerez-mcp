"""MCP server for the ZEREZ register (stdio transport).

Exposes the read-only calls of :class:`zerez.client.ZerezClient` as MCP tools, so that an
assistant can look up units, their technical data and certificates by ZEREZ ID or search the
register. Raw GraphQL and schema introspection are deliberately not exposed.

Needs the optional dependency group ``mcp``: ``uv tool install 'zerez-client[mcp]'``.
Start it with ``zerez mcp`` (or ``python -m zerez.mcp_server``).
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__
from .client import CATEGORIES, JSON, PRIMARY_ENERGY_SOURCES, ZerezClient, ZerezError

MAX_TAKE = 100

INSTRUCTIONS = """\
ZEREZ is the German central register of unit and component certificates for generating units,
storage systems and grid protection devices (VDE-AR-N 4105/4110/4120/4130).

- A unit's ZEREZ ID looks like ZE-XXXX-XXXX-0001; its certificate code is the same without the
  last group (ZE-XXXX-XXXX). Use get_unit for a ZEREZ ID, search_units to find units.
- Power values are in kW, voltages in V, currents in A.
- Matrix and inertia parameters are not public and come back empty.
- Document links from get_document_links are signed and expire after a short time.
"""

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)


def _with_download_urls(client: ZerezClient, cert: JSON) -> JSON:
    """Replace the storage locations of a certificate's documents with absolute URLs."""
    files = []
    for f in cert.get("certificateFiles") or []:
        f = dict(f)
        loc = f.pop("certificateFileStorageLocation", None)
        if loc:
            f["downloadUrl"] = client.file_url(loc)
        files.append(f)
    return {**cert, "certificateFiles": files}


def create_server(client: ZerezClient | None = None) -> MCPServer:
    """Build the MCP server. ``client`` can be injected for tests."""
    zerez = client or ZerezClient()
    server = MCPServer(
        name="zerez",
        title="ZEREZ register",
        instructions=INSTRUCTIONS,
        version=__version__,
        website_url="https://github.com/the78mole/zerez-mcp",
    )

    def call(fn: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except ZerezError as e:
            raise ToolError(str(e)) from e

    @server.tool(annotations=READ_ONLY)
    def search_units(
        keywords: Annotated[
            str | None,
            Field(
                description="Keywords separated by spaces; every keyword must appear in the "
                "model, manufacturer, ZEREZ ID or certificate number (case-insensitive)."
            ),
        ] = None,
        manufacturer: Annotated[str | None, Field(description="Manufacturer contains")] = None,
        model: Annotated[str | None, Field(description="Model name contains")] = None,
        category: Annotated[
            str | None, Field(description=f"One of: {', '.join(CATEGORIES)}")
        ] = None,
        primary_energy: Annotated[
            str | None, Field(description=f"One of: {', '.join(PRIMARY_ENERGY_SOURCES)}")
        ] = None,
        norm: Annotated[
            str | None, Field(description="Grid code contains, e.g. '4105' or '4110:2023'")
        ] = None,
        status: Annotated[
            str | None, Field(description="Certificate status contains, e.g. 'Valid'")
        ] = None,
        min_power_kw: Annotated[
            float | None, Field(description="Maximum active power at least (kW)")
        ] = None,
        max_power_kw: Annotated[
            float | None, Field(description="Maximum active power at most (kW)")
        ] = None,
        skip: Annotated[int, Field(ge=0, description="Results to skip (paging)")] = 0,
        take: Annotated[int, Field(ge=1, le=MAX_TAKE, description="Page size")] = 20,
    ) -> JSON:
        """Search registered units like the table on zerez.net, newest changes first."""
        page = call(
            zerez.search_units,
            text=keywords,
            manufacturer=manufacturer,
            model=model,
            category=category,
            primary_energy=primary_energy,
            norm=norm,
            status=status,
            min_power=min_power_kw,
            max_power=max_power_kw,
            skip=skip,
            take=take,
        )
        return {
            "totalCount": page.total_count,
            "skip": page.skip,
            "take": page.take,
            "items": page.items,
        }

    @server.tool(annotations=READ_ONLY)
    def get_unit(
        zerez_id: Annotated[
            str, Field(description="ZEREZ ID of the unit (ZE-XXXX-XXXX-0001) or its UUID")
        ],
    ) -> JSON:
        """Overview and all public technical data of one unit (power, currents, short-circuit
        and flicker values, grid feed-in, certificate)."""
        unit: JSON | None = call(zerez.get_unit, zerez_id)
        if not unit:
            raise ToolError(f"No unit found for {zerez_id!r}.")
        return unit

    @server.tool(annotations=READ_ONLY)
    def get_certificates(
        ident: Annotated[
            str,
            Field(
                description="Certificate code (ZE-XXXX-XXXX), a unit's ZEREZ ID, the "
                "certificate number or the certificate UUID"
            ),
        ],
    ) -> list[JSON]:
        """Certificates with grid codes, software versions, documents (with signed download
        URLs) and linked units. Several revisions may be returned."""
        certs: list[JSON] = call(zerez.get_certificates, ident)
        if not certs:
            raise ToolError(f"No certificate found for {ident!r}.")
        return [_with_download_urls(zerez, c) for c in certs]

    @server.tool(annotations=READ_ONLY)
    def get_certificate_chain(
        certificate_id: Annotated[
            str, Field(description="Certificate UUID (the 'id' from get_certificates)")
        ],
    ) -> list[JSON]:
        """Revision and extension chain of a certificate, with the validity of each link."""
        chain: list[JSON] = call(zerez.get_certificate_chain, certificate_id)
        return chain

    @server.tool(annotations=READ_ONLY)
    def get_document_links(
        ident: Annotated[
            str,
            Field(
                description="Certificate code, a unit's ZEREZ ID, the certificate number or "
                "the certificate UUID"
            ),
        ],
    ) -> list[JSON]:
        """Signed, short-lived download links of the certificate documents (PDF)."""
        links = []
        for cert in call(zerez.get_certificates, ident):
            for f in _with_download_urls(zerez, cert)["certificateFiles"]:
                links.append(
                    {
                        "certificateNumber": cert.get("certificateNumber"),
                        "revision": cert.get("revision"),
                        "fileName": f.get("certificateFileName"),
                        "fileType": (f.get("certificateFileType") or {}).get(
                            "certificateFileTypeName"
                        ),
                        "downloadUrl": f.get("downloadUrl"),
                    }
                )
        return links

    @server.tool(annotations=READ_ONLY)
    def list_norms() -> list[JSON]:
        """Grid codes (norm and issue date) known to the register."""
        norms: list[JSON] = call(zerez.list_norms)
        return norms

    return server


def main() -> None:
    """Run the server on stdio."""
    create_server().run("stdio")


if __name__ == "__main__":
    main()
