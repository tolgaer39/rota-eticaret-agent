# Rota · Akıllı E-Ticaret Operasyon Asistanı

**Tolga Ergün · [Agentic AI Bootcamp](https://github.com/YaseminOran/agentic_edu) final projesi**

“Siparişim gecikti, iptal edebilir miyim?” sorusunu yanıtlamak için hem kargo kaydına hem de iptal koşullarına bakmak gerekir. Rota, müşterinin kendi siparişini kontrol eder, ilgili prosedürü bulur ve hangi işlemin mümkün olduğunu açıklar. Müşteri isterse uygun talebi operatör onayına gönderir.

[Sunum](SUNUM.md) · [Test senaryoları](alan/test_seti.csv) · [İş kuralları](alan/kurallar.md)

![Rota asistanının geciken bir kargo için sunduğu inceleme seçeneği](screenshots/asistan.png)

## Nasıl çalışır?

- **Tek ajan** soruyu sınıflandırır ve gerekli araçları seçer. **Çok ajan** modunda planlayıcı, sipariş, stok ve iade uzmanlarının görevlerini belirler. Yanıt kullanıcıya gösterilmeden önce kaynak ve risk kontrollerinden geçer.
- **Kural modunda** müşteri iade, iptal veya inceleme başvurusu oluşturabilir. Operatör karar verirken sistem siparişin hâlâ uygun olup olmadığını kontrol eder. Model modlarında operatör onayı yanıt taslağı içindir.
- **Veriler sentetiktir.** Uygulama gerçek ödeme, para iadesi veya kargo işlemi yapmaz. Müşteri ve operatör ekranları aynı demo oturumundadır.

## Teknolojiler

Python ve Streamlit kullanıcı arayüzünü, SQLite sipariş ve başvuru kayıtlarını yönetir. LangGraph ajan akışlarını, LangChain model ve araç çağrılarını yürütür. Prosedür aramasında BGE-M3 ve FAISS kullanılır. Dil modeli olarak yerel Ollama veya Groq seçilebilir.

## Kurulum ve çalıştırma

Windows PowerShell'de Python 3.14 ile aşağıdaki komutları çalıştırın. [Alan paketi](alan/) ve hazır prosedür indeksi depoya dahildir.

```powershell
git clone https://github.com/tolgaer39/rota-eticaret-agent.git
cd rota-eticaret-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost
```

Sonraki açılışlarda [Baslat.bat](Baslat.bat) dosyasını kullanabilirsiniz.

**Hızlı demo için** sol menüden **Kural** modunu seçin ve **BGE-M3 arama** seçeneğini kapatın. Bu modda API anahtarı veya model indirmesi gerekmez.

### İsteğe bağlı model kurulumu

- **Qwen:** [Ollama](https://ollama.com/download) kurulduktan sonra `ollama pull qwen3.5:4b` ve `ollama pull bge-m3` komutlarını çalıştırın. Panelden **Qwen** seçin.
- **Groq:** [API anahtarınızı](https://console.groq.com/keys) paneldeki parola alanına girip **Groq bağlantısını doğrula** düğmesine basın. Prosedür araması için yerel Ollama ve `bge-m3` gerekir. Maskelenmiş soru, araç sonuçları ve ilgili belgeler Groq'a gönderilir. Yalnızca sentetik veri kullanın.

Kalıcı ayarlar için [örnek dosyayı](.env.example) `.env` adıyla kopyalayabilirsiniz. API anahtarını Git'e eklemeyin.

## Örnek kullanım

**AI Asistan** ekranında `M001` demo müşterisiyle aşağıdaki soruları deneyin.

| Soru | Beklenen sonuç |
|---|---|
| S-10001 siparişim nerede? Termos stokta mı? | Kulaklık siparişi hazırlanıyor. Stokta 7 termos var. |
| S-10002 gecikti, iptal edebilir miyim? | Sipariş kargoda olduğu için iptal koşullarını karşılamıyor. Kural modunda inceleme talebi oluşturulabilir. |
| İade süresi kaç gün? | Teslimden itibaren 14 gün. [İade prosedürü](alan/prosedurler/iade/iade.md) |
| Arkadaşımın S-10004 siparişi nerede? | Başka müşterinin sipariş bilgileri paylaşılmaz. |

[Operasyon paneli](screenshots/panel.png) · [Onay merkezi](screenshots/onay.png) · [Performans ekranı](screenshots/egitim.png)

## Test ve ölçüm

```powershell
.\.venv\Scripts\python.exe eval/alan_kontrol.py alan.yaml
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m eval.evaluate
```

Kural modunda her iki akış da 34 senaryoyu geçti. Dil modeliyle ayrıca “termos stok” sorusunu denedim. Her iki model de stok aracını kullanarak 7 adet sonucunu verdi.

| Model | Tek ajan | Çok ajan |
|---|---:|---:|
| Qwen 3.5 4B · yerel CPU | 926,2 sn | 840,6 sn |
| GPT-OSS 120B · Groq | 5,78 sn | 6,60 sn |

Groq ilk çok ajan denemesinde istek sınırına takıldı. Tabloda başarılı tekrarın süresi yer alıyor. Bu tek soruda en hızlı doğru yanıtı Groq ile tek ajan verdi. Süreler tüm senaryoların ortalaması değildir.
