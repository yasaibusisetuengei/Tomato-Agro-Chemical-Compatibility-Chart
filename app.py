from datetime import datetime
import html
import itertools
import os
import re
import unicodedata

import pandas as pd
import streamlit as st

# ----------------------------------------------------
# 1. ページ基本設定
# ----------------------------------------------------
st.set_page_config(
    page_title="トマト農薬混用事例検索アプリ",
    page_icon="🍅",
    layout="wide"
)

# モーダル表示中の背景スクロールロック＆スクロールチェーン防止CSS
st.markdown(
    """
    <style>
        .block-container {
            padding-bottom: 5rem;
        }
        /* フォールバック用（selectbox使用時） */
        div[data-baseweb="popover"] {
            z-index: 9999 !important;
            overscroll-behavior: contain !important;
        }
        div[data-baseweb="popover"] ul[role="listbox"] {
            max-height: 50dvh !important;
            overflow-y: auto !important;
            overscroll-behavior: contain !important;
            -webkit-overflow-scrolling: touch !important;
            padding-top: 8px !important;
            padding-bottom: 24px !important;
        }
        /* ポップアップ（モーダル）表示中は背後のページスクロールを防止 */
        html:has(div[data-testid="stDialog"]),
        body:has(div[data-testid="stDialog"]),
        html:has(div[role="dialog"]),
        body:has(div[role="dialog"]),
        body:has(div[data-testid="stDialog"]) [data-testid="stAppViewContainer"],
        body:has(div[data-testid="stDialog"]) [data-testid="stAppViewContainer"],
        body:has(div[data-testid="stDialog"]) section.main,
        body:has(div[data-testid="stDialog"]) section.main {
            overflow: hidden !important;
            overscroll-behavior: none !important;
        }
        /* モーダル本体をスマホ画面高さ内に収め、上端・下端の見切れを防ぐ */
        div[data-baseweb="modal"],
        div[data-testid="stDialog"] {
            overscroll-behavior: contain !important;
        }
        div[role="dialog"] {
            max-height: 90dvh !important;
            overflow-y: auto !important;
            overscroll-behavior: contain !important;
            -webkit-overflow-scrolling: touch !important;
        }
        /* モーダル内のスクロール領域（スクロールチェーン防止＋iOS慣性スクロール） */
        div[role="dialog"] [data-testid="stVerticalBlockBorderWrapper"],
        div[role="dialog"] [data-testid="stVerticalBlockBorderWrapper"] > div,
        div[role="dialog"] [style*="overflow"] {
            overscroll-behavior: contain !important;
            -webkit-overflow-scrolling: touch !important;
        }
        div[role="dialog"] [data-testid="stVerticalBlockBorderWrapper"] > div {
            max-height: 55dvh !important;
            touch-action: pan-y !important;
        }
        /* スマホで誤タップしにくい最小タップ高さ */
        div[role="dialog"] button {
            min-height: 44px;
        }
        div[data-testid="stPills"] button {
            padding: 0.25rem 0.65rem;
            font-size: 0.9rem;
        }
        /* 薬剤カード内の選択中表示（適用病害虫ポップアップ選択用） */
        .selected-filter-box {
            background-color: #f0f7ff;
            border: 1px solid #b6d4fe;
            border-radius: 0.5rem;
            padding: 0.45rem 0.7rem;
            margin-bottom: 0.45rem;
            font-weight: 600;
            color: #0b4f8c;
            word-break: break-word;
            font-size: 0.92rem;
        }
        .selected-filter-box.empty {
            background-color: #f8f9fa;
            border-color: #dee2e6;
            color: #6c757d;
            font-weight: 400;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# ----------------------------------------------------
# 1.5 外部txtファイル読み込み（エラー時は修正を促して停止）
# ----------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PASSWORD_TXT = "password.txt"
CSV_FILENAME_TXT = "csv_filename.txt"
DISEASE_NAMES_TXT = "disease_names.txt"
PEST_READING_MAP_TXT = "pest_reading_map.txt"


def _read_txt_lines_strict(filename: str) -> tuple[list[str], str | None]:
    """外部txtファイルを読み込み、(有効行リスト, エラーメッセージ) を返す"""
    path = os.path.join(BASE_DIR, filename)
    if not os.path.exists(path):
        return [], f"⚠️ `{filename}` が見つかりません。`{filename}` を配置・修正してください。"

    last_error = "文字コードまたは形式を読み取れませんでした。"
    for enc in ("utf-8-sig", "utf-8", "cp932"):
        try:
            with open(path, "r", encoding=enc) as f:
                lines = []
                for raw in f:
                    line = raw.strip().strip("\u3000")
                    if not line or line.startswith("#"):
                        continue
                    lines.append(line)
            if not lines:
                return [], f"⚠️ `{filename}` に有効な設定行がありません。`{filename}` を修正してください。"
            return lines, None
        except Exception as e:
            last_error = str(e)
            continue

    return [], f"⚠️ `{filename}` の読み込みに失敗しました（{last_error}）。`{filename}` を修正してください。"


def load_config_from_txt():
    errors = []

    password_lines, err = _read_txt_lines_strict(PASSWORD_TXT)
    if err:
        errors.append(err)
        app_password = ""
    else:
        app_password = password_lines[0]

    csv_lines, err = _read_txt_lines_strict(CSV_FILENAME_TXT)
    if err:
        errors.append(err)
        csv_filename = ""
    else:
        csv_filename = csv_lines[0]

    disease_lines, err = _read_txt_lines_strict(DISEASE_NAMES_TXT)
    if err:
        errors.append(err)
        disease_names = set()
    else:
        disease_names = set(disease_lines)

    reading_lines, err = _read_txt_lines_strict(PEST_READING_MAP_TXT)
    pest_reading_map = {}
    if err:
        errors.append(err)
    else:
        bad_lines = []
        for idx, line in enumerate(reading_lines, start=1):
            parts = re.split(r"\s*(?:=|＝|:|：|\t)\s*", line, maxsplit=1)
            if len(parts) != 2 or not parts[0] or not parts[1]:
                bad_lines.append(f"{idx}行目: {line}")
                continue
            pest_reading_map[parts[0].strip()] = parts[1].strip()
        if bad_lines:
            errors.append(
                f"⚠️ `{PEST_READING_MAP_TXT}` に書式エラーがあります（`病害虫名=読み仮名` 形式で記述してください）: "
                + " / ".join(bad_lines)
                + f" — `{PEST_READING_MAP_TXT}` を修正してください。"
            )
        if not pest_reading_map:
            errors.append(f"⚠️ `{PEST_READING_MAP_TXT}` に有効な対応付けがありません。`{PEST_READING_MAP_TXT}` を修正してください。")

    return app_password, csv_filename, disease_names, pest_reading_map, errors


APP_PASSWORD, CSV_FILENAME, DISEASE_NAMES, PEST_READING_MAP, config_errors = load_config_from_txt()
if config_errors:
    for msg in config_errors:
        st.error(msg)
    st.stop()

# ----------------------------------------------------
# 2. ログイン認証機能
# ----------------------------------------------------
def check_password():
    """指定のパスワードを入力しないとログインできないようにする認証関数"""
    if "authenticated" not in st.session_state:
        st.session_state["authenticated"] = False

    if not st.session_state["authenticated"]:
        st.title("🍅 トマト農薬混用事例検索アプリ - ログイン")
        st.warning("このアプリを利用するにはパスワードが必要です。")

        password = st.text_input("パスワードを入力してください", type="password")

        if st.button("ログイン"):
            if password == APP_PASSWORD:
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("パスワードが間違っています。")
        return False
    return True


if not check_password():
    st.stop()

# ----------------------------------------------------
# 3. タイトル・説明
# ----------------------------------------------------
st.title("🍅 トマト農薬混用事例検索アプリ")
st.caption("混用表データから、混用事例を一括で確認できます。")

# ----------------------------------------------------
# 4. 50音変換・頭文字抽出・五十音順ソート用ヘルパー関数
# ----------------------------------------------------
GOJUON_ROWS = {
    "ア行": ["あ", "い", "う", "え", "お"],
    "カ行": ["か", "き", "く", "け", "こ"],
    "サ行": ["さ", "し", "す", "せ", "そ"],
    "タ行": ["た", "ち", "つ", "て", "と"],
    "ナ行": ["な", "に", "ぬ", "ね", "の"],
    "ハ行": ["は", "ひ", "ふ", "へ", "ほ"],
    "マ行": ["ま", "み", "む", "め", "も"],
    "ヤ行": ["や", "ゆ", "よ"],
    "ラ行": ["ら", "り", "る", "れ", "ろ"],
    "ワ行": ["わ"],
    "その他": ["その他"],
}
ROW_NAMES = list(GOJUON_ROWS.keys())
HIRAGANA_LIST = [ch for chars in GOJUON_ROWS.values() for ch in chars]

SEION_MAP = str.maketrans(
    "ぁぃぅぇぉがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽゃゅょっゎゔゕゖゐゑ",
    "あいうえおかきくけこさしすせそたちつてとはひふへほはひふへほやゆよつわうかけいえ",
)

VOWEL_MAP = {}
for _ch in "あかさたなはまやらわがざだばぱぁゃゎゕ":
    VOWEL_MAP[_ch] = "あ"
for _ch in "いきしちにひみりぎじぢびぴぃゐ":
    VOWEL_MAP[_ch] = "い"
for _ch in "うくすつぬふむゆるぐずづぶぷゔぅゅ":
    VOWEL_MAP[_ch] = "う"
for _ch in "えけせてねへめれげぜでべぺぇゖゑ":
    VOWEL_MAP[_ch] = "え"
for _ch in "おこそとのほもよろをごぞどぼぽぉょ":
    VOWEL_MAP[_ch] = "お"


def _to_hiragana(text: str) -> str:
    """全角/半角を正規化し、カタカナをひらがなへ統一する"""
    normalized = unicodedata.normalize("NFKC", text).strip()
    # 表記揺れのダッシュ（例: ダブルシュータ―SE の U+2015）を長音符に統一
    normalized = normalized.replace("―", "ー").replace("—", "ー")
    return "".join(
        chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c
        for c in normalized
    )


def _expand_long_vowel(hiragana_text: str) -> str:
    """長音符 'ー' を直前文字の母音に展開する"""
    result = []
    for ch in hiragana_text:
        if ch == "ー" and result:
            vowel = VOWEL_MAP.get(result[-1])
            result.append(vowel if vowel else ch)
        else:
            result.append(ch)
    return "".join(result)


def get_initial_hiragana(text: str) -> str:
    """薬剤名の先頭文字から清音のひらがな頭文字（または 'その他'）を返す"""
    if not text or not isinstance(text, str):
        return "その他"

    hira = _to_hiragana(text)
    if not hira:
        return "その他"

    first_char = hira[0].translate(SEION_MAP)
    return first_char if first_char in HIRAGANA_LIST else "その他"


def kana_sort_key(text: str):
    """日本語の一般的な五十音順（清音→濁音→半濁音、小書き・長音符対応）のソートキーを返す"""
    if not text or not isinstance(text, str):
        return (2, "", "", "")

    normalized = unicodedata.normalize("NFKC", text).strip()
    hira_expanded = _expand_long_vowel(_to_hiragana(normalized))
    base = hira_expanded.translate(SEION_MAP)
    is_kana = bool(base) and ("あ" <= base[0] <= "ん" or base[0] == "ゔ")

    # 第1キー: かな始まりを優先（その他は後ろ）
    # 第2キー: 清音化・小書き大書き化・長音展開した文字列（例: ゲッター=けつたあ < ケンジャ=けんしや）
    # 第3キー: 清音 < 濁音 < 半濁音 のタイブレーク（Unicode順で か<が, は<ば<ぱ）
    return (0 if is_kana else 1, base, hira_expanded, normalized)


def normalize_for_search(text: str) -> str:
    """キーワード絞り込み用にひらがな・半角英数へ統一する"""
    if not text or not isinstance(text, str):
        return ""
    return _expand_long_vowel(_to_hiragana(text)).lower()


def _is_valid_label(label) -> bool:
    """空欄やUnnamedなどCSVの不要な見出しを除外判定する"""
    if pd.isna(label):
        return False
    s = str(label).strip().strip("\u3000")
    return s != "" and s.lower() != "nan" and not s.startswith("Unnamed:")


def _cell_text(val) -> str:
    """NaNやNoneを空文字に変換して文字列で返す"""
    if pd.isna(val):
        return ""
    s = str(val).strip()
    return "" if s.lower() == "nan" else s


def _split_pests(text: str) -> list:
    """'、' や ',' 区切りの適用病害虫文字列をリスト化する"""
    if not text:
        return []
    return [p.strip() for p in re.split(r"[、,，]", text) if p.strip()]


def is_disease_name(name: str) -> bool:
    """病害か害虫かを判定する（未知項目は '病' を含むかでフォールバック）"""
    if name in DISEASE_NAMES:
        return True
    return "病" in name


def pest_sort_key(name: str):
    """読み仮名ベースの五十音順ソートキーを返す"""
    reading = PEST_READING_MAP.get(name, name)
    return kana_sort_key(reading)


# ----------------------------------------------------
# 5. データ読み込み
# ----------------------------------------------------
# 通常はCSVファイル側で不要な農薬を削除してください。
# 一時的にアプリ側だけで非表示にしたい薬剤がある場合のみ、以下のように記載します。
# 例: EXCLUDED_MEDICINES = {"オレート液剤", "カウンター乳剤"}
EXCLUDED_MEDICINES = set()

BEE_COL_NAME = "マルハナバチへの影響日数"
TOBA_COL_NAME = "タバコカスミカメの死亡率（死虫率）"
PEST_COL_NAME = "適用病害虫"


@st.cache_data
def load_data(file_path: str, file_mtime: float, file_size: int):
    # file_mtime / file_size を引数に含めることで、CSV差し替え時に自動でキャッシュを更新する
    if not os.path.exists(file_path):
        return None
    for enc in ("utf-8-sig", "utf-8", "cp932"):
        for sep in ("\t", ","):
            try:
                df = pd.read_csv(file_path, index_col=0, encoding=enc, sep=sep)
                if not df.empty and df.shape[1] >= 2:
                    # 前後の半角・全角空白を除去
                    df.index = [str(i).strip().strip("\u3000") for i in df.index]
                    df.columns = [str(c).strip().strip("\u3000") for c in df.columns]

                    # 不要な空行・Unnamed行および重複行を除外
                    df = df.loc[[_is_valid_label(i) for i in df.index]]
                    df = df.loc[~df.index.duplicated(keep="first")]

                    # 先頭のメタ列（影響日数・死亡率・適用病害虫）を自動判別して保持
                    bee_c = BEE_COL_NAME if BEE_COL_NAME in df.columns else df.columns[0]
                    toba_c = TOBA_COL_NAME if TOBA_COL_NAME in df.columns else df.columns[1]
                    meta_cols = [bee_c, toba_c]
                    if PEST_COL_NAME in df.columns and PEST_COL_NAME not in meta_cols:
                        meta_cols.append(PEST_COL_NAME)

                    matrix_cols = [
                        c for c in df.columns
                        if c not in meta_cols and c != "備考" and _is_valid_label(c)
                    ]
                    df = df[meta_cols + matrix_cols]

                    # 除外リスト指定があれば行・列から除去
                    if EXCLUDED_MEDICINES:
                        df = df.loc[~df.index.isin(EXCLUDED_MEDICINES)]
                        keep_cols = meta_cols + [c for c in matrix_cols if c not in EXCLUDED_MEDICINES]
                        df = df[keep_cols]

                    return df
            except Exception:
                continue
    return None


CSV_PATH = os.path.join(BASE_DIR, CSV_FILENAME)
if not os.path.exists(CSV_PATH):
    st.error(
        f"⚠️ 混用表データ（`{CSV_FILENAME}`）が見つかりません。`{CSV_FILENAME_TXT}` の記述またはCSVファイルの配置を修正してください。"
    )
    st.stop()

stat_info = os.stat(CSV_PATH)
df_matrix = load_data(CSV_PATH, stat_info.st_mtime, stat_info.st_size)

if df_matrix is None or df_matrix.empty:
    st.error(
        f"⚠️ 混用表データ（`{CSV_FILENAME}`）の読み込みに失敗しました。`{CSV_FILENAME_TXT}` またはCSVファイルの形式を修正してください。"
    )
    st.stop()

# ----------------------------------------------------
# 6. 検索する薬剤の選択 ＆ 影響日数・死亡率・病害虫による絞り込み
# ----------------------------------------------------
st.subheader("💊 検索する薬剤の選択と絞り込み")

col_f1, col_f2 = st.columns(2)

BEE_OPTIONS = ["指定なし", "０日以下", "１日以下", "５日以下", "６日以上"]
TOBA_OPTIONS = ["指定なし", "低い（0〜30%）"]

with col_f1:
    selected_bee_cond = st.selectbox("マルハナバチへの影響日数で絞り込み", options=BEE_OPTIONS, index=0)

with col_f2:
    selected_toba_cond = st.selectbox("タバコカスミカメの死亡率（死虫率）で絞り込み", options=TOBA_OPTIONS, index=0)

# メタ列の参照・病害虫データ構築
bee_col = df_matrix.columns[0]
toba_col = df_matrix.columns[1]
pest_col = PEST_COL_NAME if PEST_COL_NAME in df_matrix.columns else None

med_pests_map = {}
discovered_pests = []

for med in df_matrix.index:
    pest_text = _cell_text(df_matrix.loc[med, pest_col]) if pest_col else ""
    pests = _split_pests(pest_text)
    med_pests_map[med] = pests
    for p in pests:
        if p not in discovered_pests:
            discovered_pests.append(p)

# 病害と害虫に分け、それぞれ読み仮名ベースの五十音順に並べる
disease_options = sorted([p for p in discovered_pests if is_disease_name(p)], key=pest_sort_key)
insect_options = sorted([p for p in discovered_pests if not is_disease_name(p)], key=pest_sort_key)
pest_options = disease_options + insect_options


def matches_pest(med_name: str, selected_pest: str) -> bool:
    """薬剤が指定された適用病害虫を含むか判定する"""
    if not selected_pest:
        return True
    return selected_pest in med_pests_map.get(med_name, [])


# グローバルフィルタリング処理（マルハナバチ・タバコカスミカメ）
filtered_medicines_set = []

for med in df_matrix.index:
    # マルハナバチ条件判定
    val_bee = df_matrix.loc[med, bee_col]
    bee_matched = True
    if selected_bee_cond != "指定なし":
        if pd.isna(val_bee) or str(val_bee).strip() in ["", "-", "nan"]:
            bee_matched = False
        else:
            nums = re.findall(r"\d+", str(val_bee))
            if nums:
                num = float(nums[0])
                if selected_bee_cond == "０日以下":
                    bee_matched = (num <= 0)
                elif selected_bee_cond == "１日以下":
                    bee_matched = (num <= 1)
                elif selected_bee_cond == "５日以下":
                    bee_matched = (num <= 5)
                elif selected_bee_cond == "６日以上":
                    bee_matched = (num >= 6)
            else:
                bee_matched = False

    # タバコカスミカメ条件判定
    val_toba = df_matrix.loc[med, toba_col]
    toba_matched = True
    if selected_toba_cond != "指定なし":
        if pd.isna(val_toba) or str(val_toba).strip() in ["", "-", "nan"]:
            toba_matched = False
        else:
            nums = re.findall(r"\d+", str(val_toba))
            if nums:
                num = float(nums[0])
                if selected_toba_cond == "低い（0〜30%）":
                    toba_matched = (num <= 30)
            else:
                toba_matched = False

    if bee_matched and toba_matched:
        filtered_medicines_set.append(med)

# 日本語の正しい五十音順で並び替え
all_medicines = sorted(set(filtered_medicines_set), key=kana_sort_key)

# 現在のグローバル条件（マルハナバチ・タバコカスミカメ）下で該当薬剤が1件以上ある病害・害虫と件数
available_disease_counts = {}
for pest in disease_options:
    cnt = sum(1 for m in all_medicines if matches_pest(m, pest))
    if cnt > 0:
        available_disease_counts[pest] = cnt

available_insect_counts = {}
for pest in insect_options:
    cnt = sum(1 for m in all_medicines if matches_pest(m, pest))
    if cnt > 0:
        available_insect_counts[pest] = cnt

available_pest_counts = {**available_disease_counts, **available_insect_counts}
available_pest_options = list(available_pest_counts.keys())

st.caption(f"現在の条件に一致する登録薬剤数: {len(all_medicines)}件")

num_select = st.number_input("選択する薬剤の数を指定してください", min_value=1, max_value=4, value=2, step=1)


def clear_medicine_filter(idx: int):
    """指定した薬剤スロットの病害虫・行・文字の絞り込みをまとめて解除する"""
    st.session_state[f"pest_{idx}"] = None
    st.session_state[f"row_{idx}"] = None
    for row_name in ROW_NAMES:
        st.session_state.pop(f"initial_{idx}_{row_name}", None)


def _select_pest(idx: int, pest_name: str):
    st.session_state[f"pest_{idx}"] = pest_name


def _clear_selected_pest(idx: int):
    st.session_state[f"pest_{idx}"] = None


def get_available_gojuon(medicines: list):
    """該当する薬剤が1件以上ある行と、各行の頭文字リストを返す（該当0件を非表示にするため）"""
    initials_present = {get_initial_hiragana(m) for m in medicines}
    available_rows = []
    available_initials_by_row = {}
    for row_name, chars in GOJUON_ROWS.items():
        present_chars = [ch for ch in chars if ch in initials_present]
        if present_chars:
            available_rows.append(row_name)
            available_initials_by_row[row_name] = present_chars
    return available_rows, available_initials_by_row


def _render_pest_button_list(idx: int, pest_counts: dict, current_pest, empty_msg: str):
    """背景スクロールと分離された独立スクロール領域に五十音順のボタン一覧を描画する"""
    if not pest_counts:
        st.info(empty_msg)
        return
    with st.container(height=340, border=True):
        st.markdown("<div style='height: 6px;'></div>", unsafe_allow_html=True)
        for pest, cnt in pest_counts.items():
            is_selected = (pest == current_pest)
            prefix = "✅ " if is_selected else ""
            label = f"{prefix}{pest}（{cnt}件）"
            if st.button(
                label,
                key=f"pick_pest_{idx}_{pest}",
                use_container_width=True,
                type="primary" if is_selected else "secondary",
                on_click=_select_pest,
                args=(idx, pest),
            ):
                st.rerun()
        st.markdown("<div style='height: 20px;'></div>", unsafe_allow_html=True)


# Streamlit 1.37+ は st.dialog、1.34〜1.36 は st.experimental_dialog を利用
_dialog_decorator = getattr(st, "dialog", None) or getattr(st, "experimental_dialog", None)

if _dialog_decorator is not None:
    @_dialog_decorator("適用病害虫を選択してください")
    def open_pest_picker_modal(idx: int, disease_counts: dict, insect_counts: dict):
        current_pest = st.session_state.get(f"pest_{idx}")
        st.caption(
            f"【薬剤 {idx + 1}】 病害: {len(disease_counts)}種 ／ 害虫: {len(insect_counts)}種（各五十音順）"
        )

        if current_pest is not None:
            st.caption(f"現在選択中: {current_pest}")
            if st.button(
                "指定なしに戻す（絞り込み解除）",
                key=f"modal_pest_clear_{idx}",
                use_container_width=True,
                on_click=_clear_selected_pest,
                args=(idx,),
            ):
                st.rerun()

        tab_disease, tab_insect = st.tabs([
            f"🦠 病害（{len(disease_counts)}種）",
            f"🐛 害虫（{len(insect_counts)}種）",
        ])
        with tab_disease:
            _render_pest_button_list(
                idx, disease_counts, current_pest,
                "現在の条件に該当する病害はありません。",
            )
        with tab_insect:
            _render_pest_button_list(
                idx, insect_counts, current_pest,
                "現在の条件に該当する害虫はありません。",
            )


def render_single_selector(label: str, options: list, key: str, placeholder: str):
    """st.pills が利用可能ならボタン形式で表示（再クリックで解除可）。
    古い Streamlit 環境では index=None の selectbox にフォールバックする。"""
    if hasattr(st, "pills"):
        return st.pills(
            label,
            options=options,
            selection_mode="single",
            key=key,
        )
    return st.selectbox(
        label,
        options=options,
        index=None,
        placeholder=placeholder,
        key=key,
    )


selected_medicines = []
# 3〜4剤でも1カードあたりの横幅を広く保つため、最大2列で折り返す
grid_cols = 1 if num_select == 1 else 2

for row_start in range(0, num_select, grid_cols):
    cols = st.columns(grid_cols)
    for offset in range(grid_cols):
        i = row_start + offset
        if i >= num_select:
            break

        with cols[offset]:
            with st.container(border=True):
                head_col, btn_col = st.columns([3, 1])
                with head_col:
                    st.markdown(f"**【 薬剤 {i + 1} 】**")
                with btn_col:
                    st.button(
                        "解除",
                        key=f"clear_{i}",
                        help="病害虫・行・頭文字の絞り込みを解除します",
                        on_click=clear_medicine_filter,
                        args=(i,),
                        use_container_width=True,
                    )

                # 1) 適用病害虫で絞り込み（病害／害虫別ポップアップ一覧・薬剤ごとに別々で指定可能）
                selected_pest = None
                if pest_options:
                    pest_key = f"pest_{i}"
                    if st.session_state.get(pest_key) not in available_pest_options:
                        st.session_state[pest_key] = None

                    st.caption("適用病害虫で絞り込み（任意）")
                    if _dialog_decorator is not None:
                        selected_pest = st.session_state.get(pest_key)
                        if selected_pest is not None:
                            cnt = available_pest_counts.get(selected_pest, 0)
                            st.markdown(
                                f"<div class='selected-filter-box'>✅ {html.escape(selected_pest)}（{cnt}件）</div>",
                                unsafe_allow_html=True,
                            )
                            pest_btn_label = "📋 病害虫を変更（一覧を開く）"
                        else:
                            st.markdown(
                                "<div class='selected-filter-box empty'>すべての病害虫（指定なし）</div>",
                                unsafe_allow_html=True,
                            )
                            pest_btn_label = "📋 病害虫で絞り込む（一覧を開く）"

                        if available_pest_options:
                            if st.button(
                                pest_btn_label,
                                key=f"open_pest_picker_{i}",
                                use_container_width=True,
                                type="secondary",
                            ):
                                open_pest_picker_modal(i, available_disease_counts, available_insect_counts)
                        else:
                            st.caption("該当する病害虫がありません。")
                    else:
                        # 古い Streamlit 環境（st.dialog 未実装）向けフォールバック
                        selected_pest = st.selectbox(
                            "適用病害虫を選択",
                            options=available_pest_options,
                            index=None,
                            placeholder="すべての病害虫（指定なし）",
                            key=pest_key,
                            label_visibility="collapsed",
                        )

                # マルハナバチ・タバコカスミカメ＋このカードの病害虫条件を適用した母集合
                card_base_medicines = [
                    m for m in all_medicines
                    if matches_pest(m, selected_pest)
                ]

                # 該当する薬剤が1件もない行・頭文字を非表示にする
                available_rows, available_initials_by_row = get_available_gojuon(card_base_medicines)

                # 絞り込み変更により非表示になった選択中の行・頭文字を安全に解除
                row_key = f"row_{i}"
                if st.session_state.get(row_key) not in available_rows:
                    st.session_state[row_key] = None

                selected_row = None
                selected_initial = None
                if available_rows:
                    # 2) 行選択（該当剤のある行のみ表示・スクロール不要・再クリックで解除可能）
                    selected_row = render_single_selector(
                        "行を選択（再クリックで解除）",
                        options=available_rows,
                        key=row_key,
                        placeholder="すべての行",
                    )

                    # 3) 選択行内に該当剤のある頭文字が2つ以上あるときだけ1文字絞り込みを表示
                    if selected_row:
                        row_initials = available_initials_by_row.get(selected_row, [])
                        init_key = f"initial_{i}_{selected_row}"
                        if st.session_state.get(init_key) not in row_initials:
                            st.session_state[init_key] = None
                        if len(row_initials) > 1:
                            selected_initial = render_single_selector(
                                f"{selected_row}をさらに絞り込み（任意・再クリックで解除）",
                                options=row_initials,
                                key=init_key,
                                placeholder="行のすべて",
                            )

                # 条件に応じて候補リストを抽出
                filtered_list = card_base_medicines
                if selected_row:
                    if selected_initial:
                        filtered_list = [
                            m for m in filtered_list
                            if get_initial_hiragana(m) == selected_initial
                        ]
                    else:
                        target_chars = set(available_initials_by_row.get(selected_row, []))
                        filtered_list = [
                            m for m in filtered_list
                            if get_initial_hiragana(m) in target_chars
                        ]

                st.caption(f"候補: {len(filtered_list)}件")

                # 4) 薬剤を選択（元のドロップダウン方式＋残り1剤時の自動選択）
                med_key = f"med_{i}"
                if filtered_list:
                    if len(filtered_list) == 1:
                        st.session_state[med_key] = filtered_list[0]
                    elif st.session_state.get(med_key) not in filtered_list:
                        st.session_state[med_key] = None

                    selected_med = st.selectbox(
                        "薬剤を選択",
                        options=filtered_list,
                        index=None,
                        placeholder="薬剤を選択してください",
                        key=med_key,
                    )
                    if selected_med is not None:
                        if len(filtered_list) == 1:
                            st.caption("※候補が1件のみのため自動選択されています")
                        med_pests = med_pests_map.get(selected_med, [])
                        if med_pests:
                            st.caption(f"適用病害虫: {'、'.join(med_pests)}")
                        selected_medicines.append(selected_med)
                else:
                    st.session_state[med_key] = None
                    st.warning("該当する薬剤がありません。絞り込みを解除するか条件を変更してください。")

st.markdown("---")

# ----------------------------------------------------
# 7. 混用結果の照会および表示
# ----------------------------------------------------
if len(set(selected_medicines)) < len(selected_medicines):
    st.error("※同じ薬剤が重複して選択されています。異なる薬剤を選択してください。")
elif len(selected_medicines) < num_select:
    remaining = num_select - len(selected_medicines)
    st.info(f"あと {remaining} 剤選択すると、混用可否の結果が表示されます。")
else:
    st.subheader("🔍 混用可否 検索結果")
    pairs = list(itertools.combinations(selected_medicines, 2))

    if pairs:
        results = []
        has_ng = has_unknown = has_warning = False

        for med1, med2 in pairs:
            res = ""
            if med1 in df_matrix.index and med2 in df_matrix.columns:
                res = str(df_matrix.loc[med1, med2])
            elif med2 in df_matrix.index and med1 in df_matrix.columns:
                res = str(df_matrix.loc[med2, med1])

            if res == "nan":
                res = ""
            res = res.strip()

            if any(k in res for k in ["×", "▲", "△"]):
                if "×" in res:
                    status = "🔴 混用不可"
                elif "▲" in res:
                    status = "🔴 混用不可（薬害問題）"
                else:
                    status = "🔴 混用不可（物理性・効力低下等）"
                has_ng = True
            elif any(k in res for k in ["○", "〇", "◯", "◎", "1", "１"]):
                if any(k in res for k in ["○", "〇", "◯"]):
                    status = "⚠️条件付き（要攪拌）"
                elif "◎" in res:
                    status = "⚠️条件付き（使用直前）"
                else:
                    status = "⚠️条件付き（混用事例1例・薬害なし）"
                has_warning = True
            elif "●" in res:
                status = "✅ 混用可能"
            else:
                status = "⚪ 不明 / 知見乏しい"
                has_unknown = True

            results.append({
                "薬剤 1": med1,
                "薬剤 2": med2,
                "混用記号": res if res else "（空欄）",
                "判定": status,
            })

        if has_ng:
            st.error("⚠️ **混用不可または問題のある組み合わせが含まれています！** 詳細をご確認ください。3剤以上の混用は推奨していません。")
        elif has_unknown:
            st.error("⚠️ **不明 / 知見乏しい組み合わせが含まれているため、混用をお勧めできない組み合わせがあります。** 3剤以上の混用は推奨していません。")
        elif has_warning:
            st.warning("⚠️ **注意が必要な条件付きの組み合わせが含まれています。** 攪拌や使用タイミングにご注意ください。3剤以上の混用は推奨していません。")
        else:
            st.success("✅ **選択されたすべての組み合わせで混用可能です。** 3剤以上の混用は推奨していません")

        st.table(pd.DataFrame(results))

# ----------------------------------------------------
# 8. 参照データプレビュー
# ----------------------------------------------------
with st.expander("📊 現在の混用表データ（令和8年7月10日 JA全農ふくれんトマト部会 令和8年7月10日の登録情報に基づくものです）"):
    updated_at = datetime.fromtimestamp(stat_info.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    st.caption(
        f"読み込み元: `{CSV_FILENAME}` ／ 登録薬剤数: {len(df_matrix)}件 ／ "
        f"ファイル更新日時: {updated_at}"
    )
    st.markdown("**【 表内の記号の凡例 】**")
    st.markdown(
        """
- **●** : 混用可能  
- **○** : 条件付き（要攪拌）  
- **◎** : 条件付き（使用直前）  
- **1** : 条件付き（混用事例が1例あり、薬害が認められなかった）  
- **×** : 混用不可  
- **▲** : 混用不可（薬害問題）  
- **△** : 混用不可（物理性・効力低下等）
        """
    )
    st.markdown("---")
    st.dataframe(df_matrix)

# ----------------------------------------------------
# 9. フッター
# ----------------------------------------------------
st.markdown("---")
st.markdown(
    """
    <div style='text-align: center; color: #555555; font-size: 0.9em; padding: 10px;'>
        <p style='color: #d9534f; font-weight: bold;'>
            ※本アプリは農薬混用の目安を提供するものです。実際の使用にあたっては、必ず農薬ボトルのラベルおよび最新の指示事項をご確認ください。
            ※この表は、農薬メーカーによる試験結果に基づき取りまとめられたものです。栽培条件、気象条件等で反応が異なる場合があるので参考として活用して下さい。
            ※登録内容は追加・変更されることがありますので、常に最新の情報を登録情報等や農薬ラベルで必ずご確認下さい。
        </p>
        <p style='font-size: 0.8em; color: #777777;'>
            This application uses open-source software libraries (Streamlit, Pandas, Python).
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)
