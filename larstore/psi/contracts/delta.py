"""Контракт delta для внешнего использования (фасад `psi.contracts`).

Клиенты видят порты, фабрики и типы ошибок, но не конкретную реализацию.
"""

from __future__ import annotations

from larstore.delta.public import IIndex as IIndex
from larstore.delta.public import IIndexFactory as IIndexFactory
from larstore.delta.public import IStore as IStore
from larstore.delta.public import IStoreFactory as IStoreFactory
from larstore.delta.public import ISummaries as ISummaries
from larstore.delta.public import LeaseMismatchError as LeaseMismatchError
from larstore.delta.public import SessionBusyError as SessionBusyError
from larstore.delta.public import SessionExistsError as SessionExistsError
from larstore.delta.public import StoreNotInitializedError as StoreNotInitializedError
from larstore.delta.public import UnknownSessionError as UnknownSessionError
from larstore.delta.public import UnknownSummaryError as UnknownSummaryError
from larstore.delta.public import dyn_from as dyn_from
from larstore.delta.public import dyn_payload as dyn_payload
from larstore.delta.public import effect_from as effect_from
from larstore.delta.public import effect_payload as effect_payload
from larstore.delta.public import lease_payload as lease_payload
from larstore.delta.public import open_index as open_index
from larstore.delta.public import open_store as open_store
from larstore.delta.public import open_summaries as open_summaries
from larstore.delta.public import pin_from as pin_from
from larstore.delta.public import pin_payload as pin_payload
from larstore.delta.public import session_payload as session_payload
from larstore.delta.public import turn_from as turn_from
from larstore.delta.public import turn_payload as turn_payload

__all__ = [
    "dyn_from",
    "dyn_payload",
    "effect_from",
    "effect_payload",
    "lease_payload",
    "pin_from",
    "pin_payload",
    "session_payload",
    "turn_from",
    "turn_payload",
    "IIndex",
    "IIndexFactory",
    "ISummaries",
    "IStore",
    "IStoreFactory",
    "LeaseMismatchError",
    "SessionBusyError",
    "SessionExistsError",
    "StoreNotInitializedError",
    "UnknownSessionError",
    "UnknownSummaryError",
    "open_index",
    "open_store",
    "open_summaries",
]
