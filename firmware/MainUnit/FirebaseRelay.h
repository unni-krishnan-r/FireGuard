#pragma once
#include <esp_http_client.h>
#include <esp_random.h>
#include <cJSON.h>
#include <time.h>

// One explicitly scoped room per gateway account for the current release.
namespace relay {
struct Mail {
  uint32_t received;
  uint8_t len;
  fg3::Frame frame;
};
static QueueHandle_t pending;
static bool clockStarted;

// Channel zero lets the station search the configured SSID across the
// driver's permitted channels. No BSSID or previous channel is pinned.
inline void network(uint32_t now) {
  static discovery::Association association;
  static uint8_t previous;
  const bool connected = WiFi.status() == WL_CONNECTED;
  const uint8_t channel = connected ? activeChannel() : 0;
  if (channel != previous) {
    Serial.printf("[WIFI] associated=%u channel=%u\n", unsigned(connected), unsigned(channel));
    previous = channel;
  }
  if (connected && !clockStarted) {
    configTime(0, 0, "time.google.com", "pool.ntp.org");
    clockStarted = true;
  }
  switch (association.tick(now, connected)) {
    case discovery::Action::Join:
      WiFi.setMinSecurity(WIFI_AUTH_WPA2_PSK);
      WiFi.begin(cloud::ssid, cloud::wifiPassword, 0, nullptr);
      break;
    case discovery::Action::Disconnect:
      WiFi.disconnect(false, false);
      break;
    default: break;
  }
}

class Https {
  esp_http_client_handle_t handle = nullptr;
  String reply;
  bool overflow = false;
  static esp_err_t receive(esp_http_client_event_t *event) {
    Https *self = static_cast<Https *>(event->user_data);
    if (event->event_id == HTTP_EVENT_ON_DATA) {
      if (self->reply.length()+event->data_len > 6144 ||
          !self->reply.concat(static_cast<const char *>(event->data), event->data_len))
        self->overflow = true;
    }
    return ESP_OK;
  }
 public:
  ~Https() { close(); }
  void close() {
    if (handle) esp_http_client_cleanup(handle);
    handle = nullptr;
  }
  int request(const String &url, esp_http_client_method_t method, const String &body, String &out) {
    if (!handle) {
      esp_http_client_config_t cfg{};
      cfg.url = url.c_str();
      cfg.cert_pem = cloud::roots;
      cfg.timeout_ms = method == HTTP_METHOD_POST ? 6500 : 1800;
      cfg.disable_auto_redirect = true;
      cfg.buffer_size_tx = 3072;
      cfg.event_handler = receive;
      cfg.user_data = this;
      handle = esp_http_client_init(&cfg);
    }
    reply = "";
    overflow = false;
    if (!handle || esp_http_client_set_url(handle, url.c_str()) != ESP_OK ||
        esp_http_client_set_method(handle, method) != ESP_OK ||
        esp_http_client_set_header(handle, "Content-Type", "application/json") != ESP_OK ||
        esp_http_client_set_post_field(handle, body.c_str(), body.length()) != ESP_OK ||
        esp_http_client_perform(handle) != ESP_OK || overflow) {
      close();
      return -1;
    }
    out = reply;
    return esp_http_client_get_status_code(handle);
  }
};

inline String login() {
  cJSON *object = cJSON_CreateObject();
  if (!object) return "";
  cJSON_AddStringToObject(object, "email", cloud::email);
  cJSON_AddStringToObject(object, "password", cloud::password);
  cJSON_AddTrueToObject(object, "returnSecureToken");
  char *body = cJSON_PrintUnformatted(object);
  cJSON_Delete(object);
  if (!body) return "";
  Https auth;
  String data, token;
  int status = auth.request(String("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=")
                            + cloud::apiKey, HTTP_METHOD_POST, body, data);
  cJSON_free(body);
  if (status == 200) {
    object = cJSON_Parse(data.c_str());
    auto id = cJSON_GetObjectItemCaseSensitive(object, "idToken");
    if (cJSON_IsString(id)) token = id->valuestring;
    cJSON_Delete(object);
  }
  return token;
}

inline bool online() {
  return WiFi.status() == WL_CONNECTED && activeChannel() && time(nullptr) > 1735689600;
}

inline void worker(void *) {
#ifdef FIREGUARD_BOOT_TRIAL
  const char *lane = "/fg4/";
#else
  const char *lane = "/fg3/";
#endif
  const String base = String("https://")+cloud::database+lane+cloud::acquisition+"/"+cloud::room;
  Https db;
  String token;
  uint32_t issued = 0, retry = 1000;
  Mail item{};
  for (;;) {
    if (!online()) {
      db.close();
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    if (!token.length() || uint32_t(millis()-issued) > 3000000) {
      db.close();
      token = login();
      if (!token.length()) {
        vTaskDelay(pdMS_TO_TICKS(retry));
        if (retry < 60000) retry = min(uint32_t(60000), retry*2);
        continue;
      }
      issued = millis();
    }
    if (xQueueReceive(pending, &item, pdMS_TO_TICKS(250)) != pdTRUE) continue;
    // The room only answers for its latest sample. Never replay queued history.
    if (uint32_t(millis()-item.received) > 650 || !online()) continue;
    String line = "\"DATA3,";
    static const char digits[] = "0123456789abcdef";
    for (int i = 0; i < item.len; ++i) {
      line += digits[item.frame.raw[i] >> 4];
      line += digits[item.frame.raw[i] & 15];
    }
    line += '"';
#ifdef FIREGUARD_BOOT_TRIAL
    // A repeated H or R has the identical MAC. Force a new RTDB event even
    // after a lost response. The receiver never uses this value for trust.
    char transmission[11];
    snprintf(transmission, sizeof(transmission), "\"%08lx:", (unsigned long)esp_random());
    line = String(transmission) + line.substring(1);
#endif
    String result;
    int code = db.request(base+"/up.json?print=silent&auth="+token, HTTP_METHOD_PUT, line, result);
    bool ok = code == 204 || code == 200;
    while (ok && item.len == fg3::DATA && online() &&
           uint32_t(millis()-item.received) < 1350 && !uxQueueMessagesWaiting(pending)) {
      code = db.request(base+"/ask.json?auth="+token, HTTP_METHOD_GET, "", result);
      ok = code == 200;
      if (!ok) break;
      fg3::Request q{};
      if (result.length() == 7+2*fg3::CONTROL && result[0] == '"' &&
          result[result.length()-1] == '"' &&
          fg3::request(result.c_str()+1, result.length()-2, q) &&
          fg3::equal16(q.raw+20, item.frame.raw+fg3::BODY) &&
          !memcmp(q.raw+4, item.frame.raw+4, 16) &&
          uint32_t(millis()-item.received) < 1600 && online()) {
        const Binding *dest = fg3::route(registry, roomCount, q.raw);
        if (dest) esp_now_send(dest->address, q.raw, sizeof(q));
        break;
      }
      vTaskDelay(pdMS_TO_TICKS(55));
    }
    if (!ok) {
      if (code == 401 || code == 403) token = "";
      db.close();
      vTaskDelay(pdMS_TO_TICKS(retry));
      retry = min(uint32_t(60000), retry*2);
    } else retry = 1000;
  }
}

inline void start() {
  if (!cloud::roots[0] || !cloud::wifiPassword[0] || roomCount != 1 ||
      strcmp(registry[0].room, cloud::room)) return;
  pending = xQueueCreate(1, sizeof(Mail));
  if (pending && xTaskCreate(worker, "fg3-cloud", 12288, nullptr, 1, nullptr) != pdPASS) {
    vQueueDelete(pending);
    pending = nullptr;
  }
}

inline void offer(const fg3::Frame &frame, uint8_t len) {
  if (!pending || (memcmp(frame.raw, "FG3D", 4) && memcmp(frame.raw, "FG3P", 4)
#ifdef FIREGUARD_BOOT_TRIAL
      && memcmp(frame.raw, "FG4H", 4) && memcmp(frame.raw, "FG4R", 4)
#endif
      )) return;
  Mail message{millis(), len, frame};
  xQueueOverwrite(pending, &message);
}
}  // namespace relay
