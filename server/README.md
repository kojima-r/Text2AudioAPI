# Text2Audio Local API

AudioX と Stable Audio Open をそれぞれ別のconda環境でローカルAPIとして起動し，
公開ゲートウェイがJSON中の `model` フィールドでバックエンドを切り替える構成です．

## 構成

```
                                      ┌──────────────────────────┐
client ──HTTP/JSON──▶ gateway:8000 ──▶│ audiox_server:8001 (env: AudioX) │
                       (env: audio)   └──────────────────────────┘
                          │           ┌──────────────────────────────────┐
                          └──────────▶│ stableaudio_server:8002 (env: audio) │
                                      └──────────────────────────────────┘
```

| サービス | デフォルトポート | conda env | 役割 |
| --- | --- | --- | --- |
| `audiox_server.py`      | 8001 | `AudioX` | AudioX バックエンド (`audiox`, `audiox-maf`, `audiox-maf-mmdit`) |
| `stableaudio_server.py` | 8002 | `audio`  | Stable Audio Open バックエンド (`stable-audio-open`) |
| `gateway.py`            | 8000 | `audio`  | 公開ルータ．JSONの `model` フィールドで振り分け |

各バックエンドは独立した uvicorn プロセスとして起動するため，依存関係の競合を避けて
それぞれのconda環境内で動作します．

## ファイル一覧

| ファイル | 内容 |
| --- | --- |
| `audiox_server.py`        | AudioX 用 FastAPI/uvicorn サーバ |
| `stableaudio_server.py`   | Stable Audio 用 FastAPI/uvicorn サーバ |
| `gateway.py`              | ルーティング用ゲートウェイ |
| `start_audiox.sh`         | AudioX サーバ起動スクリプト |
| `start_stableaudio.sh`    | Stable Audio サーバ起動スクリプト |
| `start_gateway.sh`        | ゲートウェイ起動スクリプト |
| `client_example.py`       | 動作確認用のクライアント (urllibのみ) |
| `streamlit_app.py`        | Streamlit GUI クライアント |
| `start_streamlit.sh`      | Streamlit クライアント起動スクリプト |

## 起動方法

3つのシェルでそれぞれ起動してください．いずれもこの `server/` ディレクトリ内で実行します．

```bash
./start_audiox.sh        # シェル1: AudioX バックエンド (env: AudioX)
./start_stableaudio.sh   # シェル2: Stable Audio バックエンド (env: audio)
./start_gateway.sh       # シェル3: 公開ゲートウェイ (env: audio)
```

各 `start_*.sh` は次の順で動作します:

1. スクリプト自身のあるディレクトリへ `cd`
2. conda の場所を自動検出 (`CONDA_EXE` 環境変数 → `conda` コマンド → `$HOME/miniconda3` などを順に探索)
3. 対応する conda env を activate
4. uvicorn (Python) でサーバ起動

絶対パスはハードコードしていません．`conda` が見つからない場合は `CONDA_BASE` 環境変数で
インストールルートを指定できます．

```bash
CONDA_BASE="$HOME/miniconda3" ./start_audiox.sh
```

起動時にデフォルトモデルがプリロードされます (`AUDIOX_PRELOAD=audiox-maf`,
`STABLEAUDIO_PRELOAD=stable-audio-open`)．モデルの初回ロードは時間がかかるため，
ヘルスチェックで `loaded_models` が空でないことを確認してから推論リクエストを送ってください．

## API 仕様

### `POST /v1/audio/generations`  (公開ゲートウェイ: 8000)

リクエスト (JSON):

| フィールド | 型 | 説明 |
| --- | --- | --- |
| `model` | string (必須) | `audiox` / `audiox-maf` / `audiox-maf-mmdit` / `stable-audio-open` |
| `prompt` | string | テキストプロンプト |
| `duration` | float | 生成秒数 (デフォルト 10.0) |
| `steps` | int | 拡散ステップ数 (AudioX 既定 250 / StableAudio 既定 200) |
| `seed` | int | 乱数シード |
| `negative_prompt` | string | StableAudio のみ |
| `num_waveforms_per_prompt` | int | StableAudio のみ (既定 3) |
| `cfg_scale` | float | AudioX のみ (既定 7.0) |
| `sigma_min` / `sigma_max` | float | AudioX のみ |
| `sampler_type` | string | AudioX のみ (既定 `dpmpp-3m-sde`) |
| `video_prompt` | string (base64) | AudioX のみ．動画ファイルの内容を base64 化して送信 |
| `video_format`  | string | AudioX のみ．`video_prompt` の拡張子ヒント (既定 `mp4`) |
| `video_path`    | string | AudioX のみ．サーバ上の動画ファイルへのパス (`video_prompt` の代替) |
| `audio_prompt` | string (base64) | AudioX のみ．参照音声ファイルを base64 化して送信 |
| `audio_format`  | string | AudioX のみ．`audio_prompt` の拡張子ヒント (既定 `wav`) |
| `audio_path`    | string | AudioX のみ．サーバ上の音声ファイルへのパス (`audio_prompt` の代替) |
| `return_merged_video` | bool | AudioX のみ．`video_prompt` ありのとき，生成音声と動画を合成した mp4 を返す |

レスポンス (JSON):

```json
{
  "model": "stable-audio-open",
  "backend": "stableaudio",
  "sample_rate": 44100,
  "duration": 10.0,
  "audio_base64": "<base64 WAV>",
  "format": "wav",
  "video_base64": null,
  "video_format": null
}
```

`audio_base64` は WAV をそのまま base64 エンコードしたものです．
AudioX で `video_prompt` と `return_merged_video=true` を指定した場合，
生成音声と入力動画を mux した mp4 が `video_base64` に入ります．

### `GET /health`

ゲートウェイは2つのバックエンドへ `/health` を問い合わせて集約します．
バックエンド単体の `/health` も確認可能です．

### `GET /v1/models`

ルーティング可能なモデル一覧を返します．

## ルーティング表

| `model` 値 | 振り分け先 | 内部モデル名 |
| --- | --- | --- |
| `audiox`            | AudioX サーバ (8001) | `HKUSTAudio/AudioX` |
| `audiox-maf`        | AudioX サーバ (8001) | `HKUSTAudio/AudioX-MAF` |
| `audiox-maf-mmdit`  | AudioX サーバ (8001) | `HKUSTAudio/AudioX-MAF-MMDiT` |
| `stable-audio-open` | StableAudio サーバ (8002) | `stabilityai/stable-audio-open-1.0` |

未知の `model` を渡すと 400 が返ります．

## AudioX のマルチモーダル入力

AudioX は text/video/audio の組み合わせで条件付け生成できます．用途別の指定方法:

| シナリオ | `prompt` | `video_prompt` | `audio_prompt` | 備考 |
| --- | --- | --- | --- | --- |
| Text-to-Audio (T2A)        | ○ | ―   | ―   | デフォルト動作 |
| Video-to-Music (V2M)       | ○ (任意) | ○ | ― | `audiox-maf` 系推奨 (synchformer 特徴を使う) |
| Audio-to-Audio 続き生成    | ○ (任意) | ― | ○ | 参照音声から続きを生成 |
| Video + Audio 同時条件付け | ○ (任意) | ○ | ○ | フル条件付け |

`video_prompt` / `audio_prompt` は **base64 エンコードしたバイト列** を文字列で渡します．
代替として **サーバ上のファイルパス** を `video_path` / `audio_path` で指定することもできます．

`return_merged_video=true` を付けると，AudioX サーバが入力動画と生成音声を ffmpeg
(`merge_video_audio`) で mux し，mp4 を `video_base64` フィールドに格納して返します．

## 動作確認

```bash
# ゲートウェイ経由 (推奨)
python client_example.py --model stable-audio-open --output hammer.wav
python client_example.py --model audiox-maf --prompt "Generate music for the video" --output music.wav

# 動画から BGM を生成 (V2M) し，音声付き mp4 も受け取る
python client_example.py --model audiox-maf \
    --prompt "Generate music for the video" \
    --video sample.mp4 \
    --return-merged-video \
    --output music.wav        # → music.wav と music.mp4 が保存される

# 参照音声を audio_prompt に与える
python client_example.py --model audiox \
    --prompt "Continue this melody" \
    --audio reference.wav \
    --output continued.wav

# curl の例
curl -s -X POST http://127.0.0.1:8000/v1/audio/generations \
     -H 'Content-Type: application/json' \
     -d '{"model":"stable-audio-open","prompt":"hammer hitting wood","duration":5,"seed":0}' \
     | python -c "import sys,json,base64; b=json.load(sys.stdin); open('out.wav','wb').write(base64.b64decode(b['audio_base64']))"

# バックエンド単体への直接アクセス
curl -s http://127.0.0.1:8001/health
curl -s http://127.0.0.1:8002/health
```

## Streamlit GUI クライアント

ブラウザから手軽に動作確認するための Streamlit アプリを同梱しています．

### インストール

```bash
conda activate audio          # ゲートウェイと同じ env を再利用してOK
pip install streamlit httpx
```

### 起動

```bash
./start_streamlit.sh          # http://localhost:8501 でブラウザが開く
```

`start_streamlit.sh` は以下を行います:

1. conda env を activate (`STREAMLIT_ENV` で指定，既定 `audio`)
2. `streamlit` の存在を確認 (未インストールならエラー終了)
3. `streamlit run streamlit_app.py` で 0.0.0.0:8501 をbind

### 機能

- サイドバーから **ゲートウェイURL** を切替・**ヘルスチェック**・**モデル一覧表示**
- モデル選択: `audiox` / `audiox-maf` / `audiox-maf-mmdit` / `stable-audio-open`
- AudioX 選択時は **動画/音声ファイルをアップロード** して `video_prompt` / `audio_prompt`
  として送信．`return_merged_video` のチェックボックスもあり．
- Stable Audio 選択時は `negative_prompt`, `num_waveforms_per_prompt` を編集可能
- duration / steps / seed / cfg_scale / sampler_type 等のスライダ
- 生成後はブラウザ上で WAV を **再生・ダウンロード**．
  merged video が返ってきた場合は動画プレイヤーで再生・ダウンロード可能

### 環境変数

| 変数 | 既定 | 効果 |
| --- | --- | --- |
| `GATEWAY_URL`    | `http://127.0.0.1:8000` | クライアントが叩くゲートウェイ |
| `STREAMLIT_ENV`  | `audio` | activate する conda env |
| `STREAMLIT_HOST` | `0.0.0.0` | Streamlit の bind ホスト |
| `STREAMLIT_PORT` | `8501`  | Streamlit のポート |

## 環境変数

| 変数 | 既定 | 効果 |
| --- | --- | --- |
| `CONDA_BASE`           | 自動検出 | conda インストールルート |
| `AUDIOX_ENV`           | `AudioX` | AudioX サーバが activate する env 名 |
| `STABLEAUDIO_ENV`      | `audio`  | Stable Audio サーバが activate する env 名 |
| `GATEWAY_ENV`          | `audio`  | ゲートウェイが activate する env 名 |
| `AUDIOX_HOST` / `_PORT`        | `127.0.0.1` / `8001` | AudioX サーバの bind |
| `STABLEAUDIO_HOST` / `_PORT`   | `127.0.0.1` / `8002` | Stable Audio サーバの bind |
| `GATEWAY_HOST` / `_PORT`       | `0.0.0.0` / `8000`  | ゲートウェイの bind |
| `AUDIOX_URL`           | `http://127.0.0.1:8001` | ゲートウェイから見た AudioX のURL |
| `STABLEAUDIO_URL`      | `http://127.0.0.1:8002` | ゲートウェイから見た Stable Audio のURL |
| `AUDIOX_PRELOAD`       | `audiox-maf` | AudioX サーバ起動時にロードするモデル (カンマ区切りで複数可) |
| `STABLEAUDIO_PRELOAD`  | `stable-audio-open` | Stable Audio サーバ起動時にロードするモデル |
| `GATEWAY_TIMEOUT`      | `1800`  | バックエンド呼び出しのタイムアウト秒数 |

## モデルキャッシュとプリロード

- AudioX サーバはリクエストされた `model` をオンデマンドで読み込み，プロセス内にキャッシュします．
  起動時に `AUDIOX_PRELOAD` で指定したモデルを先読みします．
- Stable Audio サーバはシングルモデル方式で，`STABLEAUDIO_PRELOAD` で指定したモデルのみ
  起動時にロードします．
- いずれもモデル本体は HuggingFace ハブからダウンロードされるため，
  事前に `huggingface-cli login` 等で認証が必要なモデルがある点に注意してください．

## トラブルシューティング

- **conda が見つからない**: `CONDA_BASE` を明示的に渡すか，シェルで `conda init` を済ませてください．
- **CUDA OOM**: 同一GPU上で AudioX と Stable Audio を同時起動するとメモリが不足することがあります．
  `CUDA_VISIBLE_DEVICES` で別GPUに分けるか，片方ずつ起動してください．
- **タイムアウト**: 拡散ステップ数や duration を大きくすると時間がかかります．
  `GATEWAY_TIMEOUT` を引き上げるか，クライアント側のタイムアウトを伸ばしてください．
- **ポート競合**: `*_PORT` 環境変数で変更可能です．ゲートウェイ側で `AUDIOX_URL` /
  `STABLEAUDIO_URL` を一致させてください．
