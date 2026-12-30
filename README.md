# Strands harnessで図入りのスライドを作る

Claude Codeで使うJinno Slide KitのSkillを[Strands harness](https://strandsagents.com/docs/user-guide/harness/)に読み込ませ、黒いテーマのスライドを10〜12枚作ります。エージェントが図を描き、検査結果やページの画像を見て修正します。エラー・警告がともに0件になればPDFとPowerPointに書き出せます。毎回完成するとは限りません。

|実行場所|ファイルと役割|
|---|---|
|AgentCore Runtime|app.py が create_harness() でエージェントを作り、Skillを読み込み、Bedrockを呼び出します。read は取得済みのZIPから参照資料と作例を読み、fetch.py は Strands の公式サイトから資料を取得します。|
|AgentCore Code Interpreter|runner.py がモデルの書いたPythonで図を作り（figures）、原稿を描画・検査します（check）。view のPNGをRuntimeがモデルに返します。build でキットと pdf.mjs がPPTXとPDFを出力します。|
|手元の端末|pack.sh と pack.py が依存ファイルをまとめ、cdk/ が環境を作ります。invoke.py で実行・回収します。results.py はRuntimeと手元の両方でS3への保存と取り出しに使います。|

作図コードにはRuntimeのAWS認証情報を渡しません。図や原稿は同じCode Interpreterセッションに置き、再検査のたびに使います。

## 準備と料金

- macOSで確認。Git、curl、tar、shasum、uv（Python 3.12）、Node.js 24、pnpm、Google Chrome、AWS CLI v2を用意します。Chromeが標準の場所にない場合は環境変数 CHROME_PATH に実行ファイルを指定します。
- AWSの検証用アカウントで us-east-1 のCDK bootstrapを済ませ、スタックの作成・削除、S3の読み書き、AgentCore Runtimeの呼び出しができる認証情報を用意します。Bedrockの米国内推論プロファイル us.anthropic.claude-haiku-5-5 が使えることも確認してください。
- 2026年12月にWeb検索を有効にして各1回試したところ、Haiku 5.5は約278秒で推論料は約0.061米ドル、Sonnet 5.5は約549秒で約1.58米ドルでした。どちらも12枚で、最終検査はエラー・警告ともに0件でした。Runtime、Code Interpreter、S3、ログなどは別料金です。モデルや入力で変動します。
- 題材と発表者はZIP作成前に brief.txt で変更します。prompt.txt は作り方の指示です。fetch の取得先は strandsagents.com に限定しています。別の題材を調べる場合は下記のWeb検索を有効にします。依頼文、生成物、操作記録がS3に保存されるため、秘密情報は含めないでください。

## Harnessの設定とWeb検索

strands-harness 0.8.0 の create_harness を使います。スライド作成の指示は instructions、Skillの場所は skills で渡します。Runtime上のシェル、ファイル操作、サブエージェント、長期記憶とセッション永続化は使いません。

検索はこのサンプルでは既定で無効です。2回目のデプロイに `-c webSearch=true` を加えると、[組み込みの web_search](https://strandsagents.com/docs/user-guide/harness/tools/web-access/) と、[AgentCore Web Search](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_InvokeWebSearch.html) の呼び出し権限が有効になります。検索は1実行4回までです。[検索料金](https://aws.amazon.com/bedrock/agentcore/pricing/)と検索結果を読むための推論料が別途かかる場合があります。

例えば brief.txt の題材を「Amazon S3のストレージクラスの選び方」に変更し、「AWS公式資料を検索し、裏付けられない数値は使わないでください」と書けます。検索語は外部に送られ、検索結果の抜粋とURLは trial.json の sources に残ります。検索結果はページ全文ではありません。発表前に出典と内容を確認してください。

## 1. ZIPを作る

このREADMEのあるディレクトリから実行します。公開キットのコミット 72b3b8c を取得し、Chromeで作例59枚を描画します。最終行に表示される一時ディレクトリを次の手順で使います。

```sh
sh pack.sh
```

```sh
export ZIP_DIR='最終行に表示されたディレクトリに置き換える'
ls "$ZIP_DIR"/*.zip
cd cdk
pnpm install --frozen-lockfile
pnpm test
(
  unset AWS_PROFILE AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
  export AWS_EC2_METADATA_DISABLED=true AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null CDK_DISABLE_VERSION_CHECK=1
  pnpm run synth
  pnpm run synth -c runtimeKey=runtime-v1.zip
  pnpm run synth -c runtimeKey=runtime-v1.zip -c sonnet=true -c webSearch=true
)
cd ..
```

synth はこのサブシェル内だけAWSの認証設定を外して実行します。

## 2. 一時環境をデプロイする

同じシェルで検証用のAWSプロファイルを選択してください。既存の StrandsSlideAgent スタックがない環境で実行します。まず非公開の暗号化S3バケットと削除用の補助リソースを作り、3ファイルを転送してからRuntimeとIAMロールを追加します。

```sh
export AWS_REGION=us-east-1
aws sts get-caller-identity --query Account --output text
aws cloudformation list-stacks --query "StackSummaries[?StackName=='StrandsSlideAgent' && StackStatus!='DELETE_COMPLETE'].StackStatus"
```

対象アカウントと空の一覧を確認します。2回のデプロイでそれぞれIAMの変更が表示されたら内容を確認して承認します。コマンドが失敗したら次に進まず、状態を確認してください。

```sh
cd cdk
pnpm exec cdk deploy StrandsSlideAgent
bucket=$(aws cloudformation describe-stacks --stack-name StrandsSlideAgent --query "Stacks[0].Outputs[?OutputKey=='BundleBucket'].OutputValue" --output text)
for file in runtime-v1.zip bundle-kit.zip bundle-skill.zip; do
  aws s3 cp "$ZIP_DIR/$file" "s3://$bucket/$file" --only-show-errors || break
done
aws s3 ls "s3://$bucket/"
```

3つのZIPがそろったことを確認し、cdk ディレクトリで続けます。

```sh
pnpm exec cdk deploy StrandsSlideAgent -c runtimeKey=runtime-v1.zip
cd ..
```

Sonnet 5.5も使う場合はモデルの利用権を確認し、2回目のdeployに -c sonnet=true を加えます。再デプロイ時もruntimeKeyを指定してください。省略するとRuntimeが削除されます。

両方のモデルとWeb検索を有効にする場合は、上の2回目のdeployを次に置き換えてください。既存のSDK版から移る場合は先に旧版の結果を回収し、旧スタックの片付け後に新しいZIPで始めてください。

```sh
pnpm exec cdk deploy StrandsSlideAgent -c runtimeKey=runtime-v1.zip -c sonnet=true -c webSearch=true
cd ..
```

## 3. 実行して結果を確認する

以下はHaikuを1回呼び出します。端末をスリープさせずに数分待ちます。H1は実行名で、同名のフォルダは再利用できません。別の実行にはH2など、SonnetにはS1などを使います。

```sh
uv run --no-project --python 3.12 --with boto3==1.45.7 python invoke.py H1 run
```

Runtimeは応答を返す前にS3へ結果を保存します。run はそのまま結果を取得します。H1/trial.json の complete と操作履歴、H1/history/d*/report.json の検査結果を確認してください。完成時は H1/slides.pdf、H1/slides.pptx、H1/slides.md がそろいます。生成されたPythonを手元で実行しないでください。

応答を失ったときや再取得の確認には、H1/request.json を残して次を実行します。recover は再推論せず、保存済みの結果を照合します。処理中は保存が終わるまで待ってください。S3への保存前に実行が失敗した場合は回収できません。

```sh
uv run --no-project --python 3.12 --with boto3==1.45.7 python invoke.py H1 recover
```

Sonnetを有効にした環境で追加の推論を1回行う場合は、次を実行します。再取得する場合は末尾の run を recover に変えます。

```sh
uv run --no-project --python 3.12 --with boto3==1.45.7 python invoke.py S1 run
```

### 1ページの見出しだけを直す

H1を生成したスタックを残したまま、同じディレクトリで実行します。H1/request.json とS3の元の結果が必要です。次の例ではHaikuを1回呼び、変更後の資料を新しい実行名 H2 で保存します。

```sh
uv run --no-project --python 3.12 --with boto3==1.45.7 python invoke.py H2 revise H1 3 '明日の天気を例に、学習だけでは答えられないことが伝わる短い見出しにしてください'
```

手元のCLIがS3から元の結果を取得し、最終稿の原稿と対応するSVG、作図コードを取り出してRuntimeに渡します。Runtimeには過去の結果を読む権限を追加しません。新しいCode Interpreterセッションでキットを展開し、作図コードは実行せずに図を再利用します。

修正時はBedrockのConverseで対象ページの原稿と指示だけをモデルに渡します。SkillやWeb検索は使いません。プログラムが指定ページの見出し1行だけを差し替え、全ページを再検査します。エラー・警告が残ると書き出しません。見出しは1ページに1つの `# ` 行、修正後は60文字以内のプレーンテキストを想定しています。本文や図の変更、会話の再開には対応していません。H2/trial.json の complete、original、replacement と、H2/history/d01/pages/ の画像を確認してください。

## 4. 片付ける

結果を手元に保存できたことを確認してから実行します。専用バケットの中身もすべて削除されます。削除確認に応答し、最後にスタックが一覧に残っていないことと、バケットの検索結果が0件になったことを確認します。バケット一覧の確認には一覧取得権限が必要です。CDK bootstrapとサービスが作ったログは削除対象外です。

```sh
cd cdk
pnpm exec cdk destroy StrandsSlideAgent -c runtimeKey=runtime-v1.zip
aws cloudformation list-stacks --query "StackSummaries[?StackName=='StrandsSlideAgent' && StackStatus!='DELETE_COMPLETE'].StackStatus"
aws s3api list-buckets --query "length(Buckets[?Name=='$bucket'])"
cd ..
```

## ライセンス

このサンプルのコードは [MITライセンス](LICENSE) で提供します。同梱フォントやビルド時に取得する素材にはそれぞれの利用条件が適用されます。

[Jinno Slide Kit](https://github.com/yuu551/jinno-slide-kit/tree/72b3b8c) はMITです。作例内の製品ロゴと人物写真は対象外です。[作例の注意事項](https://github.com/yuu551/jinno-slide-kit/blob/72b3b8c/examples/gallery/strands-ecosystem/NOTICE.txt)も確認してください。Noto Sans JPとJetBrains MonoはSIL OFL 1.1です。後者の許諾文と著作権表示は font/ にあります。ChromiumはBSD形式のライセンスと各同梱コンポーネントのライセンスに従います。約113MBの bundle-kit.zip を含め、生成したZIPは再配布しないでください。
