"""Read-only physical-device inventory of a schematic hierarchy (not a netlist check)."""
import argparse
import json
from pathlib import Path


def audit_dut(lib, cell, policy, read):
    """read(lib, cell) returns client.schematic.read(..., include_positions=True)."""
    leaves = policy["leaves"]
    blocks = set(policy["blocks"])
    kinds = {"transistor", "capacitor", "resistor"}
    top = f"{lib}/{cell}"
    if top not in blocks or blocks.intersection(leaves):
        raise ValueError("Declare the DUT in blocks; a block cannot also be a leaf")
    for master in [*blocks, *leaves]:
        parts = master.split("/")
        if len(parts) != 2 or not all(parts) or any(c in master for c in '*?[]"\\'):
            raise ValueError(f"Expected an exact library/cell: {master}")
        if parts[0].lower() in {"analoglib", "basic", "ahdllib", "bmslib"}:
            raise ValueError(f"Non-PDK master in policy: {master}")
    if not leaves or any(kind not in kinds for kind in leaves.values()):
        raise ValueError("Each approved PDK leaf must be a transistor, capacitor or resistor")

    visited = set()
    used = set()
    lvs_ignore_caps = 0

    def _is_truthy_lvs_ignore(val) -> bool:
        if val is True:
            return True
        return str(val).strip().lower() in {"t", "true", "yes", "1"}

    def visit(master, path, parents):
        nonlocal lvs_ignore_caps
        if master in parents:
            raise ValueError(f"{path}: recursive hierarchy ({master})")
        if master in visited:
            return
        data = read(*master.split("/"))
        if not data["instances"]:
            raise ValueError(f"{path}: empty or incomplete schematic ({master})")
        for inst in data["instances"]:
            if (inst.get("lib"), inst.get("cell")) == ("basic", "noConn"):
                continue  # non-electrical Cadence pin-termination marker (emits zero netlist elements)
            child = f"{inst['lib']}/{inst['cell']}"
            where = f"{path}/{inst['name']}"
            if inst.get("view") != "symbol" or inst.get("nlAction"):
                raise ValueError(f"{where}: inspect view or netlisting override for {child}")
            if child == "analogLib/cap":
                params = inst.get("params") or {}
                if _is_truthy_lvs_ignore(params.get("lvsIgnore")):
                    lvs_ignore_caps += 1
                    continue
                raise ValueError(f"{where}: analogLib/cap inside physical DUT must set lvsIgnore=t (for pre-layout parasitic estimation only)")
            if child in leaves:
                used.add(child)
            elif child in blocks:
                visit(child, where, parents | {master})
            else:
                raise ValueError(f"{where}: unapproved master {child}")
        visited.add(master)

    visit(top, top, set())
    extra = f" (+ {lvs_ignore_caps} lvsIgnore parasitic caps)" if lvs_ignore_caps else ""
    return f"Inventory OK: {len(visited)} schematic definitions, {len(used)} distinct approved leaf masters{extra}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lib", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--profile", help="Pin the confirmed named bridge connection")
    args = parser.parse_args()
    from virtuoso_bridge import VirtuosoClient
    from virtuoso_bridge.virtuoso.schematic.reader import read_connectivity

    client = VirtuosoClient.from_env(profile=args.profile) if args.profile else VirtuosoClient.from_env()
    policy = json.loads(args.policy.read_text(encoding="utf-8-sig"))
    def read(lib, cell):
        data = client.schematic.read(lib, cell, include_positions=True)
        # Enrich analogLib/cap instances with OA system property inst~>lvsIgnore (stored in inst~>prop, outside CDF!)
        if any((i.get("lib"), i.get("cell")) == ("analogLib", "cap") for i in data["instances"]):
            esc_l = lib.replace("\\", "\\\\").replace('"', '\\"')
            esc_c = cell.replace("\\", "\\\\").replace('"', '\\"')
            sk = (
                f'let((cv out) cv = dbOpenCellViewByType("{esc_l}" "{esc_c}" "schematic" "schematic" "r") '
                'when(cv out = nil foreach(ins cv~>instances when(ins~>lvsIgnore out = cons(ins~>name out))) dbClose(cv)) '
                'buildString(out ","))'
            )
            r_ign = client.execute_skill(sk)
            raw_s = (r_ign.output or "").strip().strip('"')
            ign_names = {x for x in raw_s.split(",") if x}
            for i in data["instances"]:
                if i["name"] in ign_names:
                    i.setdefault("params", {})["lvsIgnore"] = True
        # The detailed reader filters purpose=pin. Only omit actual port symbols.
        detailed = {(i["name"], i["lib"], i["cell"]) for i in data["instances"]}
        for i in read_connectivity(client, lib, cell)["instances"]:
            if (i["name"], i["lib"], i["cell"]) not in detailed:
                if (i["lib"], i["cell"]) not in {("basic", "ipin"), ("basic", "opin"), ("basic", "iopin"), ("basic", "noConn")}:
                    raise ValueError(f"{lib}/{cell}/{i['name']}: unverified pin master {i['lib']}/{i['cell']}")
        return data

    print(audit_dut(args.lib, args.cell, policy, read))


if __name__ == "__main__":
    main()
