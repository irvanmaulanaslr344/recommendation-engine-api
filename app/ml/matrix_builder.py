from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix


@dataclass(frozen=True)
class UserItemMatrix:
    matrix: csr_matrix
    user_ids: list[int]
    item_ids: list[int]
    user_to_idx: dict[int, int]
    item_to_idx: dict[int, int]
    interaction_count: int


def build_user_item_matrix(records: Sequence[tuple[int, int, float]]) -> UserItemMatrix:
    # Bentuk sparse User-Item Matrix (baris=user, kolom=item) dari data rating menggunakan Pandas
    if not records:
        raise ValueError("Data interaksi kosong, tidak dapat membentuk user-item matrix")

    df = pd.DataFrame(records, columns=["user_id", "item_id", "rating"])
    df = df.dropna(subset=["user_id", "item_id", "rating"])
    df = df[(df["rating"] >= 1.0) & (df["rating"] <= 5.0)]
    if df.empty:
        raise ValueError("Tidak ada rating valid (1-5) untuk membentuk user-item matrix")

    # Pastikan satu pasangan user-item hanya memiliki satu nilai rating akhir
    df = df.groupby(["user_id", "item_id"], as_index=False)["rating"].mean()

    user_ids = sorted(int(uid) for uid in df["user_id"].unique())
    item_ids = sorted(int(iid) for iid in df["item_id"].unique())
    user_to_idx = {uid: idx for idx, uid in enumerate(user_ids)}
    item_to_idx = {iid: idx for idx, iid in enumerate(item_ids)}

    row_indices = df["user_id"].map(user_to_idx).to_numpy(dtype=np.int32)
    col_indices = df["item_id"].map(item_to_idx).to_numpy(dtype=np.int32)
    ratings = df["rating"].to_numpy(dtype=np.float32)

    sparse_matrix = csr_matrix(
        (ratings, (row_indices, col_indices)),
        shape=(len(user_ids), len(item_ids)),
        dtype=np.float32,
    )

    return UserItemMatrix(
        matrix=sparse_matrix,
        user_ids=user_ids,
        item_ids=item_ids,
        user_to_idx=user_to_idx,
        item_to_idx=item_to_idx,
        interaction_count=len(df),
    )