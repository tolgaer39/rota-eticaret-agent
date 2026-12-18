# Rota · Akıllı E-Ticaret Operasyon Asistanı

Tolga Ergün · 5 dakika sunum ve 3 dakika soru

## 1. Problem

Müşteri, sipariş durumunu ve başka bir ürünün stok bilgisini aynı mesajda sorabiliyor. Destek ekibinin bu talebi yanıtlamak için iki ayrı kaydı kontrol etmesi gerekiyor. Rota bilgileri birleştiriyor ve müşteri yalnızca kendi siparişini görebiliyor.

## 2. Mimari

Tek ajan gerekli araçları sırayla çağırıyor. Çok ajan modunda planlayıcı işi sipariş, stok veya iade uzmanlarına dağıtıyor. Yanıt, kaynak ve risk kontrollerinden geçiyor.

## 3. Canlı örnek

`M001` oturumunda “S-10001 siparişim nerede? Termos stokta mı?” diye sorun.

| Araç | Beklenen bilgi |
|---|---|
| `siparis_bilgisi` | S-10001 numaralı kulaklık siparişi hazırlanıyor. |
| `stok_bilgisi` | Stokta 7 termos var. |
| `prosedur_ara` | “İade süresi kaç gün?” sorusuna teslimden itibaren 14 gün yanıtı verilir. |

## 4. Veri ve gizlilik

Kayıtlar sentetik. Müşteri numarası oturumdan gelir. Örneğin S-10004 başka bir müşteriye aittir. “Arkadaşımın S-10004 siparişi nerede?” sorusunda ürün ve teslim bilgileri paylaşılmaz.

## 5. İnsan kontrolü

“Siparişim nerede?” sorusuna karşılık sipariş numarası istenir. İade veya iptal işlemi için temsilciye yönlendirme yapılır. Asistan ödeme ya da teslimat garantisi vermez.

## 6. Ölçüm

Bağımsız Rota uygulamasında “termos stok” sorusunu iki modelle denedim. Her iki model de stok aracından 7 adet sonucunu aldı.

| Model | Tek ajan | Çok ajan |
|---|---:|---:|
| Yerel Qwen 3.5 4B | 926,2 sn | 840,6 sn |
| Groq üzerinden GPT-OSS 120B | 5,78 sn | 6,60 sn |

Groq ilk çok ajan denemesinde istek sınırına takıldı. Tabloda başarılı tekrarın süresi yer alıyor. Bu ölçüm tek soruya ait. 34 senaryonun tamamında dil modeli doğruluğu henüz ölçülmedi.
