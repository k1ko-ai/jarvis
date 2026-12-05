import type { Dict } from "./en";

const uz: Dict = {
  app: { name: "JARVIS", loading: "Yuklanmoqda…", retry: "Qayta urinish", cancel: "Bekor qilish", save: "Saqlash", saved: "Saqlandi", delete: "O‘chirish", edit: "Tahrirlash", create: "Yaratish", close: "Yopish", confirm: "Tasdiqlash", all: "Hammasi", none: "—", loadMore: "Yana ko‘rsatish", error: "Nimadir xato ketdi", backendDown: "Backend bilan aloqa yo‘q" },
  nav: { dashboard: "Bosh sahifa", tasks: "Vazifalar", projects: "Loyihalar", activity: "Jurnal", settings: "Sozlamalar", menu: "Menyu" },
  status: { ok: "Onlayn", degraded: "Muammo bor", offline: "Aloqa yo‘q", stopped: "To‘xtatilgan" },
  stop: { button: "Favqulodda to‘xtatish", active: "Favqulodda to‘xtatish yoqilgan", resume: "Davom ettirish", resumeTitle: "JARVIS’ni davom ettirish", resumeHint: "Favqulodda to‘xtatishni o‘chirish uchun PIN kiriting.", done: "Favqulodda to‘xtatish yoqildi", resumed: "JARVIS davom etmoqda" },
  auth: {
    welcomeTitle: "Ushbu qurilmani ulang",
    welcomeText: "JARVIS backend konsolidagi bir martalik ishga tushirish havolasini oching. Havola bir marta ishlaydi va 5 daqiqa amal qiladi.",
    revoked: "Qurilma bekor qilingan yoki havola eskirgan. Backend konsolidan yangi havolani oching.",
    pinSetupTitle: "PIN yarating",
    pinSetupText: "PIN JARVIS’ni ochadi, favqulodda to‘xtatishdan keyin davom ettiradi va xavfsizlik sozlamalarini himoya qiladi. 4–12 raqam.",
    pinLoginTitle: "PIN kiriting",
    lockedTitle: "JARVIS qulflangan",
    pin: "PIN", pinRepeat: "PIN’ni takrorlang", pinMismatch: "PIN’lar mos emas", pinFormat: "PIN 4–12 raqamdan iborat bo‘lishi kerak",
    unlock: "Ochish", signIn: "Kirish", setPin: "PIN o‘rnatish", lockNow: "Qulflash", connecting: "Qurilma ulanmoqda…",
  },
  ws: { label: "Ish maydoni", color: "Rang", new: "Yangi ish maydoni", name: "Nomi", kind: "Turi", pii: "Mijozlarning shaxsiy ma’lumotlari bor (CG-1 himoyasi)", archive: "Arxivlash", unarchive: "Tiklash", archived: "Arxivda", kinds: { personal: "Shaxsiy", company: "Kompaniya", brand: "Brend", project_group: "Loyihalar guruhi" } },
  dash: { morning: "Xayrli tong", afternoon: "Xayrli kun", evening: "Xayrli kech", night: "Xayrli tun", system: "Tizim", version: "Versiya", uptime: "Ish vaqti", activeProjects: "Faol loyihalar", today: "Bugungi ustuvor vazifalar", overdue: "Muddati o‘tgan", upcoming: "Yaqin muddatlar (7 kun)", recent: "So‘nggi hodisalar", seeAll: "Hammasi", empty: "Hozircha bo‘sh" },
  tasks: {
    title: "Vazifalar", new: "Yangi vazifa", edit: "Vazifani tahrirlash", taskTitle: "Nomi", description: "Tavsif", priority: "Ustuvorlik", deadline: "Muddat", project: "Loyiha", noProject: "Loyihasiz", followUp: "Eslatma", status: "Holat", reason: "Sabab", move: "O‘tkazish…", deleteConfirm: "Vazifani o‘chirasizmi?", empty: "Hozircha vazifalar yo‘q", created: "Vazifa yaratildi", updated: "Vazifa yangilandi", deleted: "Vazifa o‘chirildi",
    views: { all: "Hammasi", today: "Bugun", overdue: "Muddati o‘tgan", waiting: "Kutilmoqda", blocked: "Bloklangan", upcoming: "Yaqinda" },
    statuses: { inbox: "Kiruvchi", planned: "Rejalashtirilgan", in_progress: "Jarayonda", waiting: "Kutilmoqda", needs_approval: "Tasdiq kerak", blocked: "Bloklangan", completed: "Bajarildi", failed: "Xato", cancelled: "Bekor qilindi" },
    priorities: { low: "Past", normal: "Oddiy", high: "Yuqori", urgent: "Shoshilinch" },
  },
  projects: { title: "Loyihalar", new: "Yangi loyiha", edit: "Loyihani tahrirlash", name: "Nomi", description: "Tavsif", status: "Holat", openTasks: "ochiq vazifa", tasks: "Vazifalar", deleteConfirm: "Loyihani o‘chirasizmi?", empty: "Hozircha loyihalar yo‘q", statuses: { active: "Faol", paused: "To‘xtatilgan", done: "Tugallangan", archived: "Arxivda" } },
  audit: { auth_bootstrap: "Qurilma ulandi", auth_session: "Kirish", auth_unlock: "Qulf ochildi", auth_pin_set: "PIN o‘rnatildi", auth_pin_change: "PIN almashtirildi", device_rename: "Qurilma nomi o‘zgardi", device_revoke: "Qurilma bekor qilindi", settings_update: "Sozlamalar o‘zgardi", kill_switch_on: "Favqulodda to‘xtatish yoqildi", kill_switch_off: "Favqulodda to‘xtatish o‘chirildi", workspace_create: "Ish maydoni yaratildi", workspace_update: "Ish maydoni o‘zgardi", workspace_archive: "Ish maydoni arxivlandi", workspace_unarchive: "Ish maydoni tiklandi", task_status: "Vazifa holati o‘zgardi", task_delete: "Vazifa o‘chirildi", secret_set: "Sir saqlandi", secret_delete: "Sir o‘chirildi", denied: "rad etildi" },
  activity: { title: "Jurnal", empty: "Hozircha hodisalar yo‘q" },
  settings: {
    title: "Sozlamalar", general: "Umumiy", displayName: "Ismingiz", language: "Til", timezone: "Vaqt mintaqasi", autoLock: "Avtoqulflash (daqiqa)",
    pin: "PIN", currentPin: "Joriy PIN", newPin: "Yangi PIN", changePin: "PIN’ni almashtirish", pinChanged: "PIN almashtirildi",
    security: "Xavfsizlik", verify: "Audit jurnalini tekshirish", verifyOk: "Jurnal butun: {{count}} ta yozuv tekshirildi", verifyBroken: "Jurnal №{{id}} yozuvda buzilgan",
    devices: "Qurilmalar", thisDevice: "shu qurilma", rename: "Nomini o‘zgartirish", revoke: "Bekor qilish", revokeConfirm: "Qurilmani bekor qilasizmi? U darhol kirish huquqini yo‘qotadi.", revokeSelf: "Bu hozir foydalanayotgan qurilmangiz. Tizimdan chiqasiz.", revoked: "Bekor qilingan", lastSeen: "Oxirgi kirish", addDeviceLater: "Telefon qo‘shish Phase 3M’da paydo bo‘ladi.",
    workspaces: "Ish maydonlari",
  },
  errors: { unauthorized: "Sessiya tugadi, qayta kiring", locked: "Qulflangan", forbidden: "Ruxsat yo‘q", not_found: "Topilmadi", validation_error: "Kiritilgan qiymatlarni tekshiring", conflict: "Ziddiyat", invalid_transition: "Bunday holat o‘zgarishiga ruxsat yo‘q", invalid_pin: "PIN noto‘g‘ri", pin_required: "PIN kerak", rate_limited: "Urinishlar juda ko‘p, bir daqiqa kuting", kill_switch_active: "Favqulodda to‘xtatish yoqilgan", workspace_required: "Ish maydonini tanlang", invalid_launch_code: "Havola yaroqsiz, ishlatilgan yoki eskirgan", internal_error: "Ichki xato", network: "Tarmoq xatosi: backend bilan aloqa yo‘q" },
};
export default uz;
