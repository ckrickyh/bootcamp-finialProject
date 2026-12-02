# Azure Container Apps Microservice Deployment Guide

文件詳述如何將本專案的三層 Java Spring Boot 微服務（`data-supplier`、`stock-data`、`ui`）打包為容器映像檔，推送至 Docker Hub，並部署至 Azure Container Apps（ACA）環境。Docker Compose 僅供本機開發使用，不會直接上傳或執行於 ACA。

- App Link: https://ui-app.happydesert-1c704506.westus2.azurecontainerapps.io/us/heatmap
- Subscription ID: `7abd5073-c1ef-4c1e-9068-4ad08fabb9e2`
- Resource Group: `resource`
- Managed Environment: `managedEnvironment-resource-8dea`
---

## 一、 前置準備與環境檢查

### 1. 工具需求
* **Azure CLI**：已安裝並完成登入（`az login`）。
* **Java 21 & Maven**：本機編譯 Spring Boot 專案所需。
* **Docker Desktop**：映像檔打包與上傳所需（若在 Apple Silicon Mac 上執行，映像檔需指定編譯為 `linux/amd64`）。

### 2. Secrets 與環境變數
勿上傳 Finnhub、Neon、Upstash 或本機資料庫密碼寫入程式碼、映像檔或文件。本機開發時，將以下變數放在根目錄、已加入 `.gitignore` 的 `.env`，並確認該檔沒有被提交：

* `LOCAL_DB_PASSWORD`
* `FINNHUB_QUOTE_API_KEY_1` 至 `FINNHUB_QUOTE_API_KEY_5`
* `FINNHUB_HISTORY_API_KEY_1` 至 `FINNHUB_HISTORY_API_KEY_5`

部署至 Azure Container Apps 時，在各 Container App 的 **Secrets** 設定秘密值，再以 `secretref:<secret-name>` 將秘密注入對應環境變數。不要把秘密值直接放入 CLI 命令或映像檔。

建立 Container App 時，請先在 Azure Portal 的建立流程中設定 Secrets，再建立下方的環境變數參照。已存在的 app 則可先在其 **Secrets** 頁面新增秘密，再套用新的 revision。

* `data-supplier-app`：`finnhub-quote-api-key-1` 至 `finnhub-quote-api-key-5`、`finnhub-history-api-key-1` 至 `finnhub-history-api-key-5`
* `stock-data-app` 與 `ui-app`：`neon-db-url`、`neon-db-password`
* `stock-data-app`：`upstash-redis-host`、`upstash-redis-password`

### 3. 登錄庫設定（舊版 ACR 流程）
目前部署使用 Docker Hub 公開映像檔，不需要執行以下 ACR 指令。只有在改用 Azure Container Registry（ACR）時才參考本節：

```bash
# 檢查現有 ACR 清單
az acr list -o table

# 啟用 ACR 管理使用者（若 adminUserEnabled 為 false）
az acr update --name acrstock2504 --admin-enabled true

# 取得 ACR 登入密碼（後續 Container Apps 部署使用）
az acr credential show --name acrstock2504 --query "passwords[0].value" -o tsv

# 本機登入 ACR
az acr login --name acrstock2504
```

---

## 二、 階段一：編譯、建置並推送 Docker Hub 映像

### 1. 本機 Maven 編譯 JAR 檔
在專案根目錄執行以下指令，略過單元測試以加快建置流程：

```bash
# 編譯 data-supplier
cd data-supplier && mvn clean package -DskipTests && cd ..

# 編譯 stock-data
cd stock-data && mvn clean package -DskipTests && cd ..

# 編譯 ui
cd ui && mvn clean package -DskipTests && cd ..
```

### 2. 建置 Docker Hub 映像檔
Azure Container Apps 運行於 x86_64（`linux/amd64`）架構。若在 macOS Apple Silicon（M 系列晶片）建置，請加入 `--platform linux/amd64`。以下使用版本 `0.0.7` 作為範例：

```bash
# 建置 data-supplier 映像檔
docker build --platform linux/amd64 -t rickycolab/data-supplier:0.0.7 -f data-supplier/Dockerfile data-supplier/

# 建置 stock-data 映像檔
docker build --platform linux/amd64 -t rickycolab/stock-data:0.0.7 -f stock-data/Dockerfile stock-data/

# 建置 ui 映像檔
docker build --platform linux/amd64 -t rickycolab/ui:0.0.7 -f ui/Dockerfile ui/
```

### 3. 推送映像檔至 Docker Hub
登入 Docker Hub（若尚未登入）；命令會提示輸入密碼或 access token，不要將 token 寫在命令中：

```bash
docker login --username rickycolab

docker push rickycolab/data-supplier:0.0.7
docker push rickycolab/stock-data:0.0.7
docker push rickycolab/ui:0.0.7
```

---

## 三、 階段二：Azure Container Apps 微服務部署

### 1. 建立/確認 Container Apps 託管環境
若尚未建立 Managed Environment，需先建立環境以承載微服務叢集：

```bash
# 建立資源群組（若無）
az group create --name resource --location westus2

# 建立 Container Apps 託管環境（若無）
az containerapp env create \
  --name managedEnvironment-resource-8dea \
  --resource-group resource \
  --location westus2
```

### 2. 部署 `data-supplier-app`（內部行情微服務）
* 運算規格：`0.25 vCPU / 0.5 GiB`
* 網路設定：內部（`internal`），Target Port 為 `8090`

```bash
az containerapp create \
  --name data-supplier-app \
  --resource-group resource \
  --environment managedEnvironment-resource-8dea \
  --image docker.io/rickycolab/data-supplier:0.0.7 \
  --target-port 8090 \
  --ingress internal \
  --cpu 0.25 \
  --memory 0.5Gi \
  --min-replicas 1 \
  --max-replicas 1 \
  --env-vars \
    FINNHUB_QUOTE_API_KEY_1=secretref:finnhub-quote-api-key-1 \
    FINNHUB_QUOTE_API_KEY_2=secretref:finnhub-quote-api-key-2 \
    FINNHUB_QUOTE_API_KEY_3=secretref:finnhub-quote-api-key-3 \
    FINNHUB_QUOTE_API_KEY_4=secretref:finnhub-quote-api-key-4 \
    FINNHUB_HISTORY_API_KEY_1=secretref:finnhub-history-api-key-1 \
    FINNHUB_HISTORY_API_KEY_2=secretref:finnhub-history-api-key-2 \
    FINNHUB_HISTORY_API_KEY_3=secretref:finnhub-history-api-key-3 \
    FINNHUB_HISTORY_API_KEY_4=secretref:finnhub-history-api-key-4 \
    FINNHUB_HISTORY_API_KEY_5=secretref:finnhub-history-api-key-5
```

### 3. 部署 `stock-data-app`（內部資料處理與快取微服務）
* 運算規格：`0.50 vCPU / 1.0 GiB`
* 網路設定：內部（`internal`），Target Port 為 `8091`
* 整合：注入 Neon PostgreSQL 與 Upstash Redis 連線字串，並設定 `DATA_SUPPLIER_HOST` 與 `DATA_SUPPLIER_PORT`。

```bash
az containerapp create \
  --name stock-data-app \
  --resource-group resource \
  --environment managedEnvironment-resource-8dea \
  --image docker.io/rickycolab/stock-data:0.0.7 \
  --target-port 8091 \
  --ingress internal \
  --cpu 0.5 \
  --memory 1.0Gi \
  --min-replicas 1 \
  --max-replicas 1 \
  --env-vars \
    EXTERNAL_IP=remote \
    DATA_SUPPLIER_HOST=data-supplier-app \
    DATA_SUPPLIER_PORT=80 \
    SPRING_DATASOURCE_URL=secretref:neon-db-url \
    SPRING_DATASOURCE_USERNAME=neondb_owner \
    SPRING_DATASOURCE_PASSWORD=secretref:neon-db-password \
    SPRING_DATA_REDIS_HOST=secretref:upstash-redis-host \
    SPRING_DATA_REDIS_PORT=6379 \
    SPRING_DATA_REDIS_PASSWORD=secretref:upstash-redis-password \
    SPRING_DATA_REDIS_SSL_ENABLED=true
```

### 4. 部署 `ui-app`（對外前端微服務）
* 運算規格：`0.50 vCPU / 1.0 GiB`
* 網路設定：外部（`external`），Target Port 為 `8092`
* 整合：公開 FQDN 綁定與 `STOCK_DATA_HOST`、`STOCK_DATA_PORT` 設定。

```bash
az containerapp create \
  --name ui-app \
  --resource-group resource \
  --environment managedEnvironment-resource-8dea \
  --image docker.io/rickycolab/ui:0.0.7 \
  --target-port 8092 \
  --ingress external \
  --cpu 0.5 \
  --memory 1.0Gi \
  --min-replicas 1 \
  --max-replicas 1 \
  --env-vars \
    EXTERNAL_IP=remote \
    STOCK_DATA_HOST=stock-data-app \
    STOCK_DATA_PORT=80 \
    BASE_URL="https://ui-app.happydesert-1c704506.westus2.azurecontainerapps.io" \
    SPRING_DATASOURCE_URL=secretref:neon-db-url \
    SPRING_DATASOURCE_USERNAME=neondb_owner \
    SPRING_DATASOURCE_PASSWORD=secretref:neon-db-password
```

---

### 5. 日常程式碼變更與更新現有 App（Docker Hub）

程式碼修改後，依序執行「編譯 → 建置映像 → 推送至 Docker Hub → 更新 Azure Container Apps → 驗證」。以下以更新 `ui` 為例，版本 `0.0.8` 請替換為尚未使用的新 tag。Docker Hub repository 必須為公開，Azure Container Apps 才能直接拉取映像。

#### 步驟 1：編譯修改的模組
```bash
mvn -f ui/pom.xml clean package -DskipTests
```

若修改的是 `data-supplier` 或 `stock-data`，分別執行：

```bash
mvn -f data-supplier/pom.xml clean package -DskipTests
mvn -f stock-data/pom.xml clean package -DskipTests
```

#### 步驟 2：建置並推送映像至 Docker Hub
若尚未登入，先執行 `docker login --username rickycolab`。Apple Silicon Mac 建置時請指定 `linux/amd64`：

```bash
docker build --platform linux/amd64 -t rickycolab/ui:0.0.8 -f ui/Dockerfile ui/
docker push rickycolab/ui:0.0.8
```

更新其他服務時，將映像名稱與 Dockerfile 路徑換成 `data-supplier` 或 `stock-data`，並為每次程式碼變更使用新的版本 tag。

#### 步驟 3：更新 Azure Container App
指定新 tag 後，Azure Container Apps 會拉取映像並建立新的 revision；既有環境設定會保留：

```bash
az containerapp update \
  --name ui-app \
  --resource-group resource \
  --image docker.io/rickycolab/ui:0.0.8
```

若同時需要修改環境變數，請使用 Azure Container Apps 的環境變數設定；敏感值仍須使用已建立的 Secret references，不要直接放入命令。

#### 步驟 4：驗證 revision 與服務
```bash
az containerapp revision list --name ui-app --resource-group resource -o table
```

更新其他 Container App 時，將 App 名稱和映像路徑分別替換為 `data-supplier-app`／`rickycolab/data-supplier` 或 `stock-data-app`／`rickycolab/stock-data`。確認 revision 正常後，再測試 `/us/heatmap` 和歷史圖。

---

## 四、 微服務之間如何互相找到並連線

### 先分清楚兩種連接埠

* **Target Port（容器埠）**：Spring Boot 程式實際監聽的埠。本專案的 `data-supplier-app` 是 `8090`，`stock-data-app` 是 `8091`。
* **呼叫用的埠**：另一個 Container App 發 HTTP 請求時連去的埠。在 ACA 同一個 Managed Environment 內，若目標 App 開啟了 Ingress，呼叫會先到 ACA 的入口，再由 **Envoy**（ACA 用來接收和轉送網絡請求的代理程式，可想像成把請求帶到正確容器的接待員）轉送到該 App 的 Target Port。本專案的雲端呼叫設定使用 `80`。

換句話說，`80` **不是**把 Spring Boot 改成監聽 80；它是 ACA 的入口。以 `ui-app` 呼叫 `stock-data-app` 為例：

```text
ui-app
  └─ HTTP 呼叫 http://stock-data-app:80
       └─ ACA / Envoy 轉送至 stock-data-app 容器的 8091
```

`stock-data-app` 呼叫 `data-supplier-app` 也是相同原理：

```text
stock-data-app
  └─ HTTP 呼叫 http://data-supplier-app:80
       └─ ACA / Envoy 轉送至 data-supplier-app 容器的 8090
```

### 本機與 ACA 的設定差異

* 本機 Docker Compose 的容器之間直接互叫：`data-supplier-app:8090`、`stock-data-app:8091`。Compose 對外映射的 `8100`／`8101` 是給主機存取用，不是容器之間互叫時使用。
* ACA 部署時，建立 App 的 `--target-port` 仍分別設為 `8090` 和 `8091`；呼叫端則使用服務名稱及埠 `80`。
* `ProviderServiceImpl.java` 和 `UiServiceImpl.java` 透過 `@Value` 讀取主機與連接埠設定。`@Value` 是 Spring Boot 用來把設定值（例如 application.yml 或環境變數）放入 Java 欄位的註解；例如 `@Value("${service.stock-data.port:8091}")` 會讀取 `service.stock-data.port`，若沒有設定則使用冒號後的預設值 `8091`。部署指令分別傳入 `DATA_SUPPLIER_PORT=80` 和 `STOCK_DATA_PORT=80`；`EXTERNAL_IP=remote` 是用來啟用雲端 Spring profile，**它本身不會自動把連接埠改成 80**。

相關設定可查看 `stock-data/src/main/resources/application.yml`、`ui/src/main/resources/application.yml`，以及兩個服務類別中的 `@Value` 設定。

---

## 五、 驗證與維運指令

### 1. 查詢容器狀態與公開 FQDN
```bash
az containerapp list --resource-group resource -o table
```

### 2. 即時查看容器日誌（Logs）
若需排查啟動或運行異常，可查看指定容器日誌：

```bash
# 查看 ui-app 即時日誌
az containerapp logs show --name ui-app --resource-group resource --tail 50 --follow

# 查看 stock-data-app 即時日誌
az containerapp logs show --name stock-data-app --resource-group resource --tail 50 --follow

# 查看 data-supplier-app 即時日誌
az containerapp logs show --name data-supplier-app --resource-group resource --tail 50 --follow
```

### 3. 線上端點驗證
* **熱力圖介面**：`https://ui-app.happydesert-1c704506.westus2.azurecontainerapps.io/us/heatmap`
* **K 線歷史走勢圖**：`https://ui-app.happydesert-1c704506.westus2.azurecontainerapps.io/us/history/AAPL`

### 4. 費用最佳化策略（Scale to Zero）
專案展示或非使用期間，可將各容器設定為休眠模式以節省免費額度：

```bash
# 閒置時自動縮容至 0（有請求時自動喚醒）
az containerapp update --name ui-app --resource-group resource --min-replicas 0
az containerapp update --name stock-data-app --resource-group resource --min-replicas 0
az containerapp update --name data-supplier-app --resource-group resource --min-replicas 0
```

---

## 六、 歷史踩坑紀錄與重要注意事項（Mistakes & Key Considerations）

在本次部署與微服務串接過程中，曾遭遇並排查解決以下核心問題，日後維護與重新部署時必須特別留意：

### 1. ACR 管理者身分驗證未開啟（`adminUserEnabled: false`）
* **錯誤現象**：執行 `az acr login` 或 ACA 拉取映像檔時回傳 `Authentication Required` 或權限遭拒。
* **原因分析**：Azure 建立 ACR 登錄庫時，預設不會開啟管理者帳號（Admin User）。
* **正確做法**：建立 ACR 後，必須立即執行 `az acr update --name <ACR名稱> --admin-enabled true`，並以 `az acr credential show` 取得憑證注入給 Container Apps。

### 2. Mac Apple Silicon（M 系列晶片）跨平台架構不符（ARM64 vs AMD64）
* **錯誤現象**：映像檔成功推送到 ACR，但在 Container Apps 啟動時容器不斷崩潰（`CrashLoopBackOff`）或顯示 `exec format error`。
* **原因分析**：在 macOS（Apple Silicon）上執行 `docker build` 預設會編譯為 ARM64 架構，而 Azure Container Apps 底層虛擬機節點為 x86_64（AMD64）架構。
* **正確做法**：建置指令一律強制指定 `--platform linux/amd64`：
  ```bash
  docker build --platform linux/amd64 -t <映像檔標籤> -f Dockerfile .
  ```

### 3. 微服務內部通訊寫死連接埠（8090 / 8091 vs 80）
* **錯誤現象**：前端 `ui-app` 呼叫後端 `stock-data-app` 時發生 `Connection Refused` 或請求超時（Timeout 60s）。
* **原因分析**：
  * 在本地 Docker Compose 中，微服務間可直接存取 `http://stock-data-app:8091`。
  * 在 Azure Container Apps 中，若目標 App 開啟 Ingress，呼叫端連到 ACA 的入口（本專案設定為埠 `80`），再由 Envoy 轉發至容器的 Target Port（`stock-data-app` 為 `8091`，`data-supplier-app` 為 `8090`）。請勿把「呼叫用的埠」和「容器監聽的埠」混為一談。
* **正確做法**：
  * 在 Java 程式碼中將連接埠改為 `@Value("${service.xxx.port}")` 動態注入。
  * 本機容器互叫時配置 `8091`／`8090`；ACA 部署時，呼叫端配置 `80`，目標 App 的 `--target-port` 仍維持容器實際監聽的 `8091`／`8090`。

### 4. 內部微服務設定 `min-replicas 0` 導致冷啟動超時與找不到複本
* **錯誤現象**：存取網頁時後端回應 `Could not find a replica for this app`，或前端等待超過 60 秒報錯。
* **原因分析**：
  * `min-replicas 0`（縮容至零）在無外部 HTTP 流量時會將容器完全關閉。
  * Java 21 Spring Boot 冷啟動初始化（連線 Neon DB、讀取 Finnhub、建立 JPA EntityManager）約需 6 至 10 秒；若內部呼叫鏈多層休眠，會直接超出 HTTP 客戶端預設連線逾時時間。
* **正確做法**：
  * 正式運行或專案展示期間，建議將各微服務設為 `min-replicas 1`，確保容器處於隨時待命狀態（Hot Standby）。
  * 確定長期不使用且需節省免費額度時，再批次改為 `min-replicas 0`。

### 5. 免費訂用帳戶無法執行 `az acr build` 雲端建置
* **錯誤現象**：執行 `az acr build` 時報錯 `(TasksOperationsNotAllowed) ACR Tasks requests are not permitted`。
* **原因分析**：Azure 針對特定訂用帳戶（如免費試用帳戶或特定區域配額限制）預設停用 ACR Tasks 雲端自動建置功能。
* **正確做法**：回歸標準流程：本機執行 `mvn clean package -DskipTests` 編譯 JAR 檔，啟動本機 Docker Desktop 進行跨架構打包（`docker build --platform linux/amd64`），最後透過 `docker push` 直推 ACR。

### 6. JVM 記憶體規格不足引發 OOMKilled
* **錯誤現象**：容器啟動到一半突然無預警重啟，日誌中斷無錯誤訊息。
* **原因分析**：Java 21 搭配 Spring Boot、Hibernate 與 HikariCP 連線池在初始化時需要充足記憶體，若配置小於 0.5 GiB，容易在載入實體類別時觸發 Linux 核心 OOM（Out Of Memory）終止程序。
* **正確做法**：
  * 輕量轉發服務（`data-supplier`）：配置 `0.25 vCPU / 0.5 GiB`。
  * 具備資料庫與快取連線的服務（`stock-data`、`ui`）：至少配置 `0.50 vCPU / 1.0 GiB`。

### 7. 映像檔版本標籤覆蓋快取陷阱
* **錯誤現象**：修改 Java 程式碼並推送同名標籤（如 `0.0.1`）後，Azure 容器未更新至最新版本。
* **原因分析**：Container Apps 節點可能快取了舊的同名映像檔層（Image Layer）。
* **正確做法**：每次程式碼有實質變更時，建議更新映像檔版本號標籤（如 `0.0.2`、`0.0.3`），並在更新 Container App 時明確指定最新標籤。
