#pragma once
// Copy into a private build directory as FirebaseConfig.h. Never commit it.
// All settings below are intentionally unusable examples.
namespace cloud {
constexpr char ssid[] = "example-only";
constexpr char wifiPassword[] = "example-only";
constexpr char database[] = "demo-example-default-rtdb.firebaseio.com";
constexpr char acquisition[] = "00000000-0000-4000-8000-000000000000";
constexpr char room[] = "B1-F1-R101";
constexpr char apiKey[] = "example-only";
constexpr char email[] = "gateway@example.invalid";
constexpr char password[] = "example-only";
// PEM trust roots for identitytoolkit.googleapis.com and the exact RTDB host.
constexpr char roots[] = "";
}
