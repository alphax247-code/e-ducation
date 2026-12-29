// pm2 start deploy/ecosystem.config.js
// Keep exactly ONE worker: live-room state lives in memory.
module.exports = {
  apps: [{
    name: "e-ducation",
    cwd: __dirname + "/..",
    script: ".venv/bin/gunicorn",
    args: "--workers 1 --threads 64 --timeout 120 --bind 127.0.0.1:8080 run:app",
    interpreter: "none",
    env: {
      PAYMENTS_MODE: "manual",
      // For automatic mobile money: PAYMENTS_MODE: "gateway" and the next four (see README, "Payment gateway contract").
      // M-Pesa: PAYMENTS_MODE: "mpesa" with MPESA_BASE_URL, MPESA_API_KEY, MPESA_PUBLIC_KEY, MPESA_SERVICE_PROVIDER_CODE.
      // School prices: SCHOOL_TIERS: "Small:100:150000,Medium:300:350000" (name:max students:MZN cents per month).
      GATEWAY_URL: "", GATEWAY_KEY: "", GATEWAY_WEBHOOK_SECRET: "", PUBLIC_URL: "https://school.example.com",
      COOKIE_SECURE: "1",
      STAFF_2FA: "1",
      PAYMENT_INSTRUCTIONS: "Send the amount by M-Pesa or e-Mola to 8X XXX XXXX, then enter the transaction ID.",
      TURN_URL: "turn:school.example.com:3478",
      // Without these, sign-up codes are only printed in the server log. Set them before launch.
      SMTP_HOST: "smtp.example.com", SMTP_PORT: "587", SMTP_USER: "", SMTP_PASSWORD: "", SMTP_FROM: "e-Ducation <no-reply@school.example.com>",
      SMS_WEBHOOK_URL: "", SMS_WEBHOOK_TOKEN: "", SMS_REMINDERS: "0",
      DEFAULT_COUNTRY_CODE: "258",
      TURN_SECRET: "replace-with-a-long-random-string",
    },
  }],
};
