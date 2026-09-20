"""Closed CellEdge wire-contract tests."""

from __future__ import annotations

import struct
from base64 import b64decode, b64encode
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CELL_EDGE_FORMAT_VERSION,
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeCodecError,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellGraphEdge,
    CellGraphNode,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    cell_edge_command_bytes,
    cell_edge_command_digest,
    cell_edge_revision_content_hash,
    decode_cell_edge_command,
    decode_create_cell_edges,
    decode_create_cell_edges_result,
    decode_revise_cell_edges,
    decode_revise_cell_edges_result,
    decode_traverse_cell_graph,
    decode_traverse_cell_graph_result,
    encode_create_cell_edges,
    encode_create_cell_edges_result,
    encode_revise_cell_edges,
    encode_revise_cell_edges_result,
    encode_traverse_cell_graph,
    encode_traverse_cell_graph_result,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload

_MAX_WIRE_BYTES = 262_144
_CellEdgeParser = Callable[[object], object]
_GOLDEN_WIRE_LITERALS: dict[str, tuple[str, str]] = {
    "create_request": (
        (
            "43554345014d00000002000000046b696e645300000006637265617465000000077061796c6f61644d00000002000000096d"
            "75746174696f6e7341000000014d000000080000000a636f6d6d616e645f6964530000002430303030303030302d30303030"
            "2d303030302d303030302d3030303030303030303030330000000d65766964656e63655f726566734100000000000000096f"
            "7065726174696f6e53000000066372656174650000000872656c6174696f6e5300000008535550504f525453000000067265"
            "766965774d000000020000000a7265766965775f7265664e0000000c7265766965775f7374617465530000000c6e6f745f72"
            "657175697265640000000e736f757263655f63656c6c5f6964530000002430303030303030302d303030302d303030302d30"
            "3030302d3030303030303030303030310000000e7461726765745f63656c6c5f6964530000002430303030303030302d3030"
            "30302d303030302d303030302d30303030303030303030303200000006776569676874443fe0000000000000000000097465"
            "6e616e745f6964530000000874656e616e742d61"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAAZjcmVhdGUAAAAHcGF5bG9hZE0AAAACAAAACW11dGF0aW9uc0EAAAABTQAAAAgAA"
            "AAKY29tbWFuZF9pZFMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDAzAAAADWV2aWRlbmNlX3JlZnNBAAAAA"
            "AAAAAlvcGVyYXRpb25TAAAABmNyZWF0ZQAAAAhyZWxhdGlvblMAAAAIU1VQUE9SVFMAAAAGcmV2aWV3TQAAAAIAAAAKcmV2aWV3X"
            "3JlZk4AAAAMcmV2aWV3X3N0YXRlUwAAAAxub3RfcmVxdWlyZWQAAAAOc291cmNlX2NlbGxfaWRTAAAAJDAwMDAwMDAwLTAwMDAtM"
            "DAwMC0wMDAwLTAwMDAwMDAwMDAwMQAAAA50YXJnZXRfY2VsbF9pZFMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwM"
            "DAwMDAyAAAABndlaWdodEQ/4AAAAAAAAAAAAAl0ZW5hbnRfaWRTAAAACHRlbmFudC1h"
        ),
    ),
    "revise_request": (
        (
            "43554345014d00000002000000046b696e645300000006726576697365000000077061796c6f61644d00000002000000096d"
            "75746174696f6e7341000000014d000000070000000a636f6d6d616e645f6964530000002430303030303030302d30303030"
            "2d303030302d303030302d30303030303030303030303600000007656467655f6964530000002430303030303030302d3030"
            "30302d303030302d303030302d3030303030303030303030340000000d65766964656e63655f726566734100000000000000"
            "1465787065637465645f7265766973696f6e5f6964530000002430303030303030302d303030302d303030302d303030302d"
            "303030303030303030303035000000096f7065726174696f6e5300000006726576697365000000067265766965774d000000"
            "020000000a7265766965775f7265664e0000000c7265766965775f7374617465530000000c6e6f745f726571756972656400"
            "000006776569676874443fe80000000000000000000974656e616e745f6964530000000874656e616e742d61"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAAZyZXZpc2UAAAAHcGF5bG9hZE0AAAACAAAACW11dGF0aW9uc0EAAAABTQAAAAcAA"
            "AAKY29tbWFuZF9pZFMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDA2AAAAB2VkZ2VfaWRTAAAAJDAwMDAwM"
            "DAwLTAwMDAtMDAwMC0wMDAwLTAwMDAwMDAwMDAwNAAAAA1ldmlkZW5jZV9yZWZzQQAAAAAAAAAUZXhwZWN0ZWRfcmV2aXNpb25fa"
            "WRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwMDAwMDAwMDAwNQAAAAlvcGVyYXRpb25TAAAABnJldmlzZQAAAAZyZXZpZ"
            "XdNAAAAAgAAAApyZXZpZXdfcmVmTgAAAAxyZXZpZXdfc3RhdGVTAAAADG5vdF9yZXF1aXJlZAAAAAZ3ZWlnaHREP+gAAAAAAAAAA"
            "AAJdGVuYW50X2lkUwAAAAh0ZW5hbnQtYQ=="
        ),
    ),
    "traverse_request": (
        (
            "43554345014d00000002000000046b696e6453000000087472617665727365000000077061796c6f61644d00000006000000"
            "0e656e747279706f696e745f6964734100000001530000002430303030303030302d303030302d303030302d303030302d30"
            "3030303030303030303031000000056c696d697449000000000000000a000000086d61785f686f7073490000000000000001"
            "0000000972656c6174696f6e7341000000000000000573636f70654d00000003000000096d61785f64657074684e00000004"
            "6d6f6465530000000674656e616e7400000004706174684e0000000974656e616e745f6964530000000874656e616e742d61"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAAh0cmF2ZXJzZQAAAAdwYXlsb2FkTQAAAAYAAAAOZW50cnlwb2ludF9pZHNBAAAAA"
            "VMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDAxAAAABWxpbWl0SQAAAAAAAAAKAAAACG1heF9ob3BzSQAAA"
            "AAAAAABAAAACXJlbGF0aW9uc0EAAAAAAAAABXNjb3BlTQAAAAMAAAAJbWF4X2RlcHRoTgAAAARtb2RlUwAAAAZ0ZW5hbnQAAAAEc"
            "GF0aE4AAAAJdGVuYW50X2lkUwAAAAh0ZW5hbnQtYQ=="
        ),
    ),
    "create_result": (
        (
            "43554345014d00000002000000046b696e64530000000d6372656174655f726573756c74000000077061796c6f61644d0000"
            "0002000000086465636973696f6e53000000076170706c696564000000056974656d7341000000014d000000040000000465"
            "6467654d0000000d0000000a637265617465645f61745300000014323032362d30372d33305430303a30303a30305a000000"
            "07656467655f6964530000002430303030303030302d303030302d303030302d303030302d30303030303030303030303400"
            "00000d65766964656e63655f726566734100000000000000066f726967696e53000000036170690000000872656c6174696f"
            "6e5300000008535550504f525453000000067265766965774d000000020000000a7265766965775f7265664e0000000c7265"
            "766965775f7374617465530000000c6e6f745f72657175697265640000000b7265766973696f6e5f69645300000024303030"
            "30303030302d303030302d303030302d303030302d3030303030303030303030350000000f7265766973696f6e5f6e756d62"
            "65724900000000000000010000000e736f757263655f63656c6c5f6964530000002430303030303030302d303030302d3030"
            "30302d303030302d3030303030303030303030310000000e7461726765745f63656c6c5f6964530000002430303030303030"
            "302d303030302d303030302d303030302d3030303030303030303030320000000974656e616e745f6964530000000874656e"
            "616e742d610000000a757064617465645f61745300000014323032362d30372d33305430303a30303a30305a000000067765"
            "69676874443fe0000000000000000000056661756c744e0000000b696e7075745f696e646578490000000000000000000000"
            "06737461747573530000000763726561746564"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAA1jcmVhdGVfcmVzdWx0AAAAB3BheWxvYWRNAAAAAgAAAAhkZWNpc2lvblMAAAAHY"
            "XBwbGllZAAAAAVpdGVtc0EAAAABTQAAAAQAAAAEZWRnZU0AAAANAAAACmNyZWF0ZWRfYXRTAAAAFDIwMjYtMDctMzBUMDA6MDA6M"
            "DBaAAAAB2VkZ2VfaWRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwMDAwMDAwMDAwNAAAAA1ldmlkZW5jZV9yZWZzQQAAA"
            "AAAAAAGb3JpZ2luUwAAAANhcGkAAAAIcmVsYXRpb25TAAAACFNVUFBPUlRTAAAABnJldmlld00AAAACAAAACnJldmlld19yZWZOA"
            "AAADHJldmlld19zdGF0ZVMAAAAMbm90X3JlcXVpcmVkAAAAC3JldmlzaW9uX2lkUwAAACQwMDAwMDAwMC0wMDAwLTAwMDAtMDAwM"
            "C0wMDAwMDAwMDAwMDUAAAAPcmV2aXNpb25fbnVtYmVySQAAAAAAAAABAAAADnNvdXJjZV9jZWxsX2lkUwAAACQwMDAwMDAwMC0wM"
            "DAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDEAAAAOdGFyZ2V0X2NlbGxfaWRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwM"
            "DAwMDAwMDAwMgAAAAl0ZW5hbnRfaWRTAAAACHRlbmFudC1hAAAACnVwZGF0ZWRfYXRTAAAAFDIwMjYtMDctMzBUMDA6MDA6MDBaA"
            "AAABndlaWdodEQ/4AAAAAAAAAAAAAVmYXVsdE4AAAALaW5wdXRfaW5kZXhJAAAAAAAAAAAAAAAGc3RhdHVzUwAAAAdjcmVhdGVk"
        ),
    ),
    "revise_result": (
        (
            "43554345014d00000002000000046b696e64530000000d7265766973655f726573756c74000000077061796c6f61644d0000"
            "0002000000086465636973696f6e53000000076170706c696564000000056974656d7341000000014d000000040000000465"
            "6467654d0000000d0000000a637265617465645f61745300000014323032362d30372d33305430303a30303a30305a000000"
            "07656467655f6964530000002430303030303030302d303030302d303030302d303030302d30303030303030303030303400"
            "00000d65766964656e63655f726566734100000000000000066f726967696e53000000036170690000000872656c6174696f"
            "6e5300000008535550504f525453000000067265766965774d000000020000000a7265766965775f7265664e0000000c7265"
            "766965775f7374617465530000000c6e6f745f72657175697265640000000b7265766973696f6e5f69645300000024303030"
            "30303030302d303030302d303030302d303030302d3030303030303030303030350000000f7265766973696f6e5f6e756d62"
            "65724900000000000000010000000e736f757263655f63656c6c5f6964530000002430303030303030302d303030302d3030"
            "30302d303030302d3030303030303030303030310000000e7461726765745f63656c6c5f6964530000002430303030303030"
            "302d303030302d303030302d303030302d3030303030303030303030320000000974656e616e745f6964530000000874656e"
            "616e742d610000000a757064617465645f61745300000014323032362d30372d33305430303a30303a30305a000000067765"
            "69676874443fe0000000000000000000056661756c744e0000000b696e7075745f696e646578490000000000000000000000"
            "06737461747573530000000772657669736564"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAA1yZXZpc2VfcmVzdWx0AAAAB3BheWxvYWRNAAAAAgAAAAhkZWNpc2lvblMAAAAHY"
            "XBwbGllZAAAAAVpdGVtc0EAAAABTQAAAAQAAAAEZWRnZU0AAAANAAAACmNyZWF0ZWRfYXRTAAAAFDIwMjYtMDctMzBUMDA6MDA6M"
            "DBaAAAAB2VkZ2VfaWRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwMDAwMDAwMDAwNAAAAA1ldmlkZW5jZV9yZWZzQQAAA"
            "AAAAAAGb3JpZ2luUwAAAANhcGkAAAAIcmVsYXRpb25TAAAACFNVUFBPUlRTAAAABnJldmlld00AAAACAAAACnJldmlld19yZWZOA"
            "AAADHJldmlld19zdGF0ZVMAAAAMbm90X3JlcXVpcmVkAAAAC3JldmlzaW9uX2lkUwAAACQwMDAwMDAwMC0wMDAwLTAwMDAtMDAwM"
            "C0wMDAwMDAwMDAwMDUAAAAPcmV2aXNpb25fbnVtYmVySQAAAAAAAAABAAAADnNvdXJjZV9jZWxsX2lkUwAAACQwMDAwMDAwMC0wM"
            "DAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDEAAAAOdGFyZ2V0X2NlbGxfaWRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwM"
            "DAwMDAwMDAwMgAAAAl0ZW5hbnRfaWRTAAAACHRlbmFudC1hAAAACnVwZGF0ZWRfYXRTAAAAFDIwMjYtMDctMzBUMDA6MDA6MDBaA"
            "AAABndlaWdodEQ/4AAAAAAAAAAAAAVmYXVsdE4AAAALaW5wdXRfaW5kZXhJAAAAAAAAAAAAAAAGc3RhdHVzUwAAAAdyZXZpc2Vk"
        ),
    ),
    "traverse_result": (
        (
            "43554345014d00000002000000046b696e64530000000f74726176657273655f726573756c74000000077061796c6f61644d"
            "0000000300000005656467657341000000014d0000000b0000000c636f6e74656e745f686173685300000040616161616161"
            "6161616161616161616161616161616161616161616161616161616161616161616161616161616161616161616161616161"
            "616161616161616100000005646570746849000000000000000100000007656467655f696453000000243030303030303030"
            "2d303030302d303030302d303030302d3030303030303030303030340000000d65766964656e63655f726566734100000000"
            "000000066f726967696e53000000036170690000000872656c6174696f6e5300000008535550504f52545300000006726576"
            "6965774d000000020000000a7265766965775f7265664e0000000c7265766965775f7374617465530000000c6e6f745f7265"
            "7175697265640000000b7265766973696f6e5f6964530000002430303030303030302d303030302d303030302d303030302d"
            "3030303030303030303030350000000e736f757263655f63656c6c5f6964530000002430303030303030302d303030302d30"
            "3030302d303030302d3030303030303030303030310000000e7461726765745f63656c6c5f69645300000024303030303030"
            "30302d303030302d303030302d303030302d30303030303030303030303200000006776569676874443fe000000000000000"
            "0000056e6f64657341000000024d000000060000000763656c6c5f6964530000002430303030303030302d303030302d3030"
            "30302d303030302d3030303030303030303030310000000963656c6c5f6b696e645300000007636f6e636570740000000d64"
            "6973706c61795f6c6162656c4e0000000a73636f70655f70617468530000000d706f727461626c652e746573740000000b73"
            "6f757263655f747970655300000004746573740000000a7669736962696c697479530000000674656e616e744d0000000600"
            "00000763656c6c5f6964530000002430303030303030302d303030302d303030302d303030302d3030303030303030303030"
            "320000000963656c6c5f6b696e645300000007636f6e636570740000000d646973706c61795f6c6162656c4e0000000a7363"
            "6f70655f70617468530000000d706f727461626c652e746573740000000b736f757263655f74797065530000000474657374"
            "0000000a7669736962696c697479530000000674656e616e74000000097472756e636174656446"
        ),
        (
            "base64:Q1VDRQFNAAAAAgAAAARraW5kUwAAAA90cmF2ZXJzZV9yZXN1bHQAAAAHcGF5bG9hZE0AAAADAAAABWVkZ2VzQQAAAAFNA"
            "AAACwAAAAxjb250ZW50X2hhc2hTAAAAQGFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhY"
            "WFhYWFhYWFhYWFhYWEAAAAFZGVwdGhJAAAAAAAAAAEAAAAHZWRnZV9pZFMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwM"
            "DAwMDAwMDA0AAAADWV2aWRlbmNlX3JlZnNBAAAAAAAAAAZvcmlnaW5TAAAAA2FwaQAAAAhyZWxhdGlvblMAAAAIU1VQUE9SVFMAA"
            "AAGcmV2aWV3TQAAAAIAAAAKcmV2aWV3X3JlZk4AAAAMcmV2aWV3X3N0YXRlUwAAAAxub3RfcmVxdWlyZWQAAAALcmV2aXNpb25fa"
            "WRTAAAAJDAwMDAwMDAwLTAwMDAtMDAwMC0wMDAwLTAwMDAwMDAwMDAwNQAAAA5zb3VyY2VfY2VsbF9pZFMAAAAkMDAwMDAwMDAtM"
            "DAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDAxAAAADnRhcmdldF9jZWxsX2lkUwAAACQwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wM"
            "DAwMDAwMDAwMDIAAAAGd2VpZ2h0RD/gAAAAAAAAAAAABW5vZGVzQQAAAAJNAAAABgAAAAdjZWxsX2lkUwAAACQwMDAwMDAwMC0wM"
            "DAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDEAAAAJY2VsbF9raW5kUwAAAAdjb25jZXB0AAAADWRpc3BsYXlfbGFiZWxOAAAACnNjb"
            "3BlX3BhdGhTAAAADXBvcnRhYmxlLnRlc3QAAAALc291cmNlX3R5cGVTAAAABHRlc3QAAAAKdmlzaWJpbGl0eVMAAAAGdGVuYW50T"
            "QAAAAYAAAAHY2VsbF9pZFMAAAAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDAyAAAACWNlbGxfa2luZFMAAAAHY"
            "29uY2VwdAAAAA1kaXNwbGF5X2xhYmVsTgAAAApzY29wZV9wYXRoUwAAAA1wb3J0YWJsZS50ZXN0AAAAC3NvdXJjZV90eXBlUwAAA"
            "AR0ZXN0AAAACnZpc2liaWxpdHlTAAAABnRlbmFudAAAAAl0cnVuY2F0ZWRG"
        ),
    ),
}

_GOLDEN_COMMAND_RAW_HEX = (
    "43554345014d000000080000000a636f6d6d616e645f6964530000002430303030303030302d303030302d303030302d3030"
    "30302d3030303030303030303030330000000d65766964656e63655f726566734100000000000000096f7065726174696f6e"
    "53000000066372656174650000000872656c6174696f6e5300000008535550504f525453000000067265766965774d000000"
    "020000000a7265766965775f7265664e0000000c7265766965775f7374617465530000000c6e6f745f726571756972656400"
    "00000e736f757263655f63656c6c5f6964530000002430303030303030302d303030302d303030302d303030302d30303030"
    "30303030303030310000000e7461726765745f63656c6c5f6964530000002430303030303030302d303030302d303030302d"
    "303030302d30303030303030303030303200000006776569676874443fe0000000000000"
)
_GOLDEN_COMMAND_BASE64 = (
    "base64:Q1VDRQFNAAAACAAAAApjb21tYW5kX2lkUwAAACQwMDAwMDAwMC0wMDAwLTAwMDAtMDAwMC0wMDAwMDAwMDAwMDMAAAANZ"
    "XZpZGVuY2VfcmVmc0EAAAAAAAAACW9wZXJhdGlvblMAAAAGY3JlYXRlAAAACHJlbGF0aW9uUwAAAAhTVVBQT1JUUwAAAAZyZXZpZ"
    "XdNAAAAAgAAAApyZXZpZXdfcmVmTgAAAAxyZXZpZXdfc3RhdGVTAAAADG5vdF9yZXF1aXJlZAAAAA5zb3VyY2VfY2VsbF9pZFMAA"
    "AAkMDAwMDAwMDAtMDAwMC0wMDAwLTAwMDAtMDAwMDAwMDAwMDAxAAAADnRhcmdldF9jZWxsX2lkUwAAACQwMDAwMDAwMC0wMDAwL"
    "TAwMDAtMDAwMC0wMDAwMDAwMDAwMDIAAAAGd2VpZ2h0RD/gAAAAAAAA"
)
_GOLDEN_REVISION_RAW_HEX = (
    "4d000000070000000d65766964656e63655f726566734100000000000000066f726967696e53000000036170690000000872"
    "656c6174696f6e5300000008535550504f525453000000067265766965774d000000020000000a7265766965775f7265664e"
    "0000000c7265766965775f7374617465530000000c6e6f745f72657175697265640000000e736f757263655f63656c6c5f69"
    "64530000002430303030303030302d303030302d303030302d303030302d3030303030303030303030310000000e74617267"
    "65745f63656c6c5f6964530000002430303030303030302d303030302d303030302d303030302d3030303030303030303030"
    "3200000006776569676874443fe0000000000000"
)


def _wire_bytes(payload: ContextUnitPayload) -> bytes:
    tagged = payload["canonical_payload_bytes"]
    if not isinstance(tagged, str) or not tagged.startswith("base64:"):
        raise AssertionError("expected tagged canonical CellEdge bytes")
    return b64decode(tagged.removeprefix("base64:"), validate=True)


def _wire_payload(raw: bytes) -> ContextUnitPayload:
    return {
        "format_version": CELL_EDGE_FORMAT_VERSION,
        "canonical_payload_bytes": "base64:" + b64encode(raw).decode("ascii"),
    }


def _review() -> CellEdgeReviewInput:
    return CellEdgeReviewInput(review_state="not_required")


def _create_mutation(
    *,
    source_cell_id: UUID | None = None,
    target_cell_id: UUID | None = None,
    relation: CellRelation = CellRelation.SUPPORTS,
) -> CreateCellEdgeMutation:
    return CreateCellEdgeMutation(
        command_id=uuid4(),
        source_cell_id=source_cell_id or uuid4(),
        target_cell_id=target_cell_id or uuid4(),
        relation=relation,
        weight=0.5,
        evidence_refs=(),
        review=_review(),
    )


def _create_input() -> CreateCellEdgesInput:
    return CreateCellEdgesInput(tenant_id="tenant-a", mutations=(_create_mutation(),))


def _projection() -> CellEdgeProjection:
    timestamp = datetime(2026, 7, 30, tzinfo=UTC)
    return CellEdgeProjection(
        tenant_id="tenant-a",
        edge_id=uuid4(),
        revision_id=uuid4(),
        revision_number=1,
        source_cell_id=uuid4(),
        target_cell_id=uuid4(),
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=_review(),
        origin="api",
        created_at=timestamp,
        updated_at=timestamp,
    )


def _applied_item(*, index: int = 0) -> CellEdgeBatchItem:
    return CellEdgeBatchItem(input_index=index, status="created", edge=_projection())


def _rejected_item(*, index: int = 1) -> CellEdgeBatchItem:
    return CellEdgeBatchItem(
        input_index=index,
        status="rejected",
        fault=CellEdgeFault(code=CellEdgeFaultCode.BATCH_ABORTED),
    )


def _create_result() -> CellEdgeBatchResult:
    return CellEdgeBatchResult(decision="applied", items=(_applied_item(),))


def _revise_input(projection: CellEdgeProjection) -> ReviseCellEdgesInput:
    return ReviseCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            ReviseCellEdgeMutation(
                command_id=uuid4(),
                edge_id=projection.edge_id,
                expected_revision_id=projection.revision_id,
                weight=0.75,
                evidence_refs=(),
                review=_review(),
            ),
        ),
    )


def _traverse_input(entrypoint_id: UUID) -> TraverseCellGraphInput:
    return TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(entrypoint_id,),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=10,
    )


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(
            lambda: CellEdgeBatchResult(decision="applied", items=()),
            id="empty",
        ),
        pytest.param(
            lambda: CellEdgeBatchResult(decision="applied", items=(_applied_item(index=1),)),
            id="noncontiguous",
        ),
        pytest.param(
            lambda: CellEdgeBatchResult(
                decision="applied",
                items=(_applied_item(), _rejected_item()),
            ),
            id="mixed",
        ),
    ],
)
def test_batch_result_rejects_empty_noncontiguous_or_mixed_decisions(
    build: Callable[[], CellEdgeBatchResult],
) -> None:
    with pytest.raises(ValueError):
        build()


def test_create_wire_round_trip_is_binary_and_exact() -> None:
    payload = _create_input()
    wire_payload = encode_create_cell_edges(payload)

    assert wire_payload["format_version"] == CELL_EDGE_FORMAT_VERSION
    assert not _wire_bytes(wire_payload).startswith(b"{")
    decoded = decode_create_cell_edges(wire_payload)
    assert decoded == payload
    assert decoded.tenant_id == "tenant-a"


def test_command_ledger_bytes_decode_to_the_exact_mutation() -> None:
    mutation = _create_input().mutations[0]

    assert decode_cell_edge_command(cell_edge_command_bytes(mutation)) == mutation


def test_revision_hash_is_stable_and_sensitive_to_complete_revision_state() -> None:
    mutation = _create_input().mutations[0]
    content = CellEdgeRevisionContent(
        source_cell_id=mutation.source_cell_id,
        target_cell_id=mutation.target_cell_id,
        relation=mutation.relation,
        weight=mutation.weight,
        evidence_refs=mutation.evidence_refs,
        review=mutation.review,
        origin="api",
    )
    baseline = cell_edge_revision_content_hash(content)

    assert cell_edge_revision_content_hash(content.model_copy()) == baseline
    assert cell_edge_revision_content_hash(content.model_copy(update={"weight": 0.75})) != baseline
    assert cell_edge_revision_content_hash(content.model_copy(update={"origin": "migration"})) != baseline


def test_create_mutation_rejects_unreviewed_opposes_without_evidence() -> None:
    with pytest.raises(ValueError):
        _create_mutation(relation=CellRelation.OPPOSES)


def test_decoder_rejects_wrong_command_kind_before_domain_use() -> None:
    envelope = encode_create_cell_edges(_create_input())

    with pytest.raises(CellEdgeCodecError):
        decode_revise_cell_edges(envelope)


def test_decoder_rejects_duplicate_noncanonical_map_keys() -> None:
    duplicate_key = b"kind"
    raw = (
        b"CUCE\x01M"
        + struct.pack(">I", 2)
        + struct.pack(">I", len(duplicate_key))
        + duplicate_key
        + b"S"
        + struct.pack(">I", 6)
        + b"create"
        + struct.pack(">I", len(duplicate_key))
        + duplicate_key
        + b"S"
        + struct.pack(">I", 6)
        + b"create"
    )

    with pytest.raises(CellEdgeCodecError):
        decode_create_cell_edges(_wire_payload(raw))


def test_decoder_rejects_noncanonical_uuid_lexeme() -> None:
    payload = _create_input()
    source_id = payload.mutations[0].source_cell_id
    wire_payload = encode_create_cell_edges(payload)
    noncanonical = _wire_bytes(wire_payload).replace(
        str(source_id).encode(),
        str(source_id).upper().encode(),
        1,
    )

    with pytest.raises(CellEdgeCodecError):
        decode_create_cell_edges(_wire_payload(noncanonical))


def test_decoder_translates_domain_validation_to_codec_error() -> None:
    wire_payload = encode_create_cell_edges(_create_input())
    invalid_relation = _wire_bytes(wire_payload).replace(b"SUPPORTS", b"INVALID!", 1)

    with pytest.raises(CellEdgeCodecError):
        decode_create_cell_edges(_wire_payload(invalid_relation))


def test_command_decoder_translates_domain_validation_to_codec_error() -> None:
    command = cell_edge_command_bytes(_create_input().mutations[0]).replace(b"SUPPORTS", b"INVALID!", 1)

    with pytest.raises(CellEdgeCodecError):
        decode_cell_edge_command(command)


def test_create_preserves_duplicate_logical_identities_for_typed_batch_rejection() -> None:
    source_id = uuid4()
    target_id = uuid4()
    payload = CreateCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            _create_mutation(source_cell_id=source_id, target_cell_id=target_id),
            _create_mutation(source_cell_id=source_id, target_cell_id=target_id),
        ),
    )
    decoded = decode_create_cell_edges(encode_create_cell_edges(payload))

    assert decoded == payload
    assert decoded.tenant_id == "tenant-a"
    assert len(decoded.mutations) == 2


def test_traversal_v1_round_trip_preserves_exact_provenance() -> None:
    source_id = uuid4()
    target_id = uuid4()
    traversal = CellGraphTraversal(
        nodes=tuple(
            CellGraphNode(
                cell_id=cell_id,
                cell_kind="concept",
                scope_path="portable.test",
                source_type="test",
                visibility="tenant",
            )
            for cell_id in (source_id, target_id)
        ),
        edges=(
            CellGraphEdge(
                edge_id=uuid4(),
                revision_id=uuid4(),
                content_hash="a" * 64,
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                depth=1,
                evidence_refs=(),
                review=_review(),
                origin="api",
            ),
        ),
        truncated=False,
    )
    wire_payload = encode_traverse_cell_graph_result(traversal)
    decoded = decode_traverse_cell_graph_result(wire_payload)

    assert wire_payload["format_version"] == CELL_EDGE_FORMAT_VERSION
    assert decoded == traversal
    assert decoded.edges[0].origin == "api"


def test_traversal_result_is_deterministically_truncated_to_wire_budget() -> None:
    cell_ids = tuple(uuid4() for _ in range(1_001))
    nodes = tuple(
        CellGraphNode(
            cell_id=cell_id,
            cell_kind="concept",
            scope_path="portable.test",
            source_type="test",
            visibility="tenant",
            display_label="x" * 256,
        )
        for cell_id in cell_ids
    )
    edges = tuple(
        CellGraphEdge(
            edge_id=uuid4(),
            revision_id=uuid4(),
            content_hash="a" * 64,
            source_cell_id=cell_ids[index],
            target_cell_id=cell_ids[index + 1],
            relation=CellRelation.SUPPORTS,
            weight=0.5,
            depth=1,
            evidence_refs=(),
            review=_review(),
            origin="api",
        )
        for index in range(1_000)
    )
    encoded = encode_traverse_cell_graph_result(CellGraphTraversal(nodes=nodes, edges=edges, truncated=False))
    decoded = decode_traverse_cell_graph_result(encoded)

    assert len(_wire_bytes(encoded)) <= _MAX_WIRE_BYTES
    assert decoded.truncated is True
    assert len(decoded.edges) < len(edges)
    assert {edge.source_cell_id for edge in decoded.edges}.union(edge.target_cell_id for edge in decoded.edges) <= {
        node.cell_id for node in decoded.nodes
    }


def test_every_contextunit_cell_edge_parser_rejects_each_noncanonical_outer_form() -> None:
    projection = _projection()
    create_result = _create_result()
    revise_result = CellEdgeBatchResult(
        decision="applied",
        items=(CellEdgeBatchItem(input_index=0, status="revised", edge=projection),),
    )
    parser_payloads: tuple[tuple[_CellEdgeParser, ContextUnitPayload], ...] = (
        (decode_create_cell_edges, encode_create_cell_edges(_create_input())),
        (decode_revise_cell_edges, encode_revise_cell_edges(_revise_input(projection))),
        (
            decode_traverse_cell_graph,
            encode_traverse_cell_graph(_traverse_input(projection.source_cell_id)),
        ),
        (decode_create_cell_edges_result, encode_create_cell_edges_result(create_result)),
        (decode_revise_cell_edges_result, encode_revise_cell_edges_result(revise_result)),
        (
            decode_traverse_cell_graph_result,
            encode_traverse_cell_graph_result(CellGraphTraversal(nodes=(), edges=(), truncated=False)),
        ),
    )

    for parser, canonical in parser_payloads:
        raw = _wire_bytes(canonical)
        invalid_payloads: tuple[object, ...] = (
            {**canonical, "unknown": True},
            {**canonical, "format_version": "contextunity.celledge/v2"},
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "not-tagged",
            },
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "base64:***",
            },
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "base64:AB==",
            },
            {
                "format_version": CELL_EDGE_FORMAT_VERSION,
                "canonical_payload_bytes": "base64:" + "A" * 400_000,
            },
            _wire_payload(raw + b"N"),
            _wire_payload(b"x" * (_MAX_WIRE_BYTES + 1)),
        )
        for payload in invalid_payloads:
            with pytest.raises(CellEdgeCodecError):
                parser(payload)


def test_command_ledger_parser_rejects_oversized_canonical_bytes() -> None:
    with pytest.raises(CellEdgeCodecError):
        decode_cell_edge_command(b"x" * (_MAX_WIRE_BYTES + 1))


@pytest.mark.parametrize(
    "content_hash",
    [
        "",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        "sha256:" + "a" * 64,
    ],
)
def test_revision_ref_rejects_noncanonical_content_hash(content_hash: str) -> None:
    with pytest.raises(ValueError):
        CellEdgeRevisionRef(
            edge_id=uuid4(),
            revision_id=uuid4(),
            content_hash=content_hash,
        )


def _golden_models() -> tuple[
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
    CellEdgeBatchResult,
    CellEdgeBatchResult,
    CellGraphTraversal,
    CreateCellEdgeMutation,
    CellEdgeRevisionContent,
]:
    review = CellEdgeReviewInput(review_state="not_required")
    source_id = UUID("00000000-0000-0000-0000-000000000001")
    target_id = UUID("00000000-0000-0000-0000-000000000002")
    command_id = UUID("00000000-0000-0000-0000-000000000003")
    edge_id = UUID("00000000-0000-0000-0000-000000000004")
    revision_id = UUID("00000000-0000-0000-0000-000000000005")
    revision_command_id = UUID("00000000-0000-0000-0000-000000000006")
    timestamp = datetime(2026, 7, 30, tzinfo=UTC)
    create_mutation = CreateCellEdgeMutation(
        command_id=command_id,
        source_cell_id=source_id,
        target_cell_id=target_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=review,
    )
    create_input = CreateCellEdgesInput(tenant_id="tenant-a", mutations=(create_mutation,))
    projection = CellEdgeProjection(
        tenant_id="tenant-a",
        edge_id=edge_id,
        revision_id=revision_id,
        revision_number=1,
        source_cell_id=source_id,
        target_cell_id=target_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=review,
        origin="api",
        created_at=timestamp,
        updated_at=timestamp,
    )
    revise_input = ReviseCellEdgesInput(
        tenant_id="tenant-a",
        mutations=(
            ReviseCellEdgeMutation(
                command_id=revision_command_id,
                edge_id=edge_id,
                expected_revision_id=revision_id,
                weight=0.75,
                evidence_refs=(),
                review=review,
            ),
        ),
    )
    traversal = CellGraphTraversal(
        nodes=tuple(
            CellGraphNode(
                cell_id=cell_id,
                cell_kind="concept",
                scope_path="portable.test",
                source_type="test",
                visibility="tenant",
            )
            for cell_id in (source_id, target_id)
        ),
        edges=(
            CellGraphEdge(
                edge_id=edge_id,
                revision_id=revision_id,
                content_hash="a" * 64,
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                depth=1,
                evidence_refs=(),
                review=review,
                origin="api",
            ),
        ),
        truncated=False,
    )
    return (
        create_input,
        revise_input,
        TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=10,
        ),
        CellEdgeBatchResult(
            decision="applied",
            items=(CellEdgeBatchItem(input_index=0, status="created", edge=projection),),
        ),
        CellEdgeBatchResult(
            decision="applied",
            items=(CellEdgeBatchItem(input_index=0, status="revised", edge=projection),),
        ),
        traversal,
        create_mutation,
        CellEdgeRevisionContent(
            source_cell_id=source_id,
            target_cell_id=target_id,
            relation=CellRelation.SUPPORTS,
            weight=0.5,
            evidence_refs=(),
            review=review,
            origin="api",
        ),
    )


def test_public_cell_edge_encoders_preserve_pre_rewrite_wire_literals() -> None:
    (
        create_input,
        revise_input,
        traverse_input,
        create_result,
        revise_result,
        traversal,
        command,
        revision_content,
    ) = _golden_models()
    payloads: tuple[tuple[str, ContextUnitPayload], ...] = (
        ("create_request", encode_create_cell_edges(create_input)),
        ("revise_request", encode_revise_cell_edges(revise_input)),
        ("traverse_request", encode_traverse_cell_graph(traverse_input)),
        ("create_result", encode_create_cell_edges_result(create_result)),
        ("revise_result", encode_revise_cell_edges_result(revise_result)),
        ("traverse_result", encode_traverse_cell_graph_result(traversal)),
    )

    for name, payload in payloads:
        raw_hex, base64 = _GOLDEN_WIRE_LITERALS[name]
        assert payload["canonical_payload_bytes"] == base64
        assert _wire_bytes(payload) == bytes.fromhex(raw_hex)

    command_bytes = cell_edge_command_bytes(command)
    assert command_bytes == bytes.fromhex(_GOLDEN_COMMAND_RAW_HEX)
    assert "base64:" + b64encode(command_bytes).decode("ascii") == _GOLDEN_COMMAND_BASE64
    assert cell_edge_command_digest(command) == "efa61d0c017c94f2bea67f4f362ca1e71b17a6f6a9bd0ecff1d7e0d52af45f11"
    assert (
        cell_edge_revision_content_hash(revision_content)
        == "f6873b8a097a5167e97c902d24aac60c0cf2fee39715d01df00c586ab13a8b4d"
    )
