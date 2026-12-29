from __future__ import annotations

from app.contracts import PeerGroup, RawDocument
from app.core.errors import InvalidField
from app.repository.db.store import Store


def all_groups(store: Store) -> list[PeerGroup]:
    return store.find(PeerGroup)


def group_named(store: Store, name: str, synthetic: bool) -> PeerGroup:
    """The group of this name, made when it does not exist yet."""
    name = " ".join(name.split())
    if not name:
        raise InvalidField("the peer group needs a name")
    for group in all_groups(store):
        if group.synthetic == synthetic and group.name.casefold() == name.casefold():
            return group
    group = PeerGroup(name=name, synthetic=synthetic)
    store.add([group])
    return group


def own_group(store: Store, company: str, synthetic: bool) -> PeerGroup:
    """A new and empty group for one company, also when another company has the same name."""
    taken = {g.name.casefold() for g in all_groups(store)}
    name, number = f"Peers of {company}", 2
    while name.casefold() in taken:
        name, number = f"Peers of {company} ({number})", number + 1
    return group_named(store, name, synthetic)


def group_of(store: Store, group_id: str, synthetic: bool | None) -> PeerGroup:
    """The chosen group; real and synthetic data never meet, and None takes what the group is."""
    found = next((g for g in all_groups(store) if g.id == group_id), None)
    if found is None:
        raise InvalidField("this peer group does not exist")
    if synthetic is not None and found.synthetic != synthetic:
        raise InvalidField("a peer group is either real or synthetic, like its companies")
    return found


def files_in(store: Store) -> dict[str, int]:
    """Number of files that people brought into each group."""
    out: dict[str, int] = {}
    for d in store.find(RawDocument):
        if d.group_id and d.run_id is None and d.doc_type != "withdrawn":
            out[d.group_id] = out.get(d.group_id, 0) + 1
    return out
