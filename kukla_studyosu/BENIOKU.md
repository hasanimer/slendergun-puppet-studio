# Kukla Stüdyosu

Fotoğraftaki kişilerin yerine 3B mankenler koyan, onları kukla gibi oynatan ve hareketi Kling ya da Google Omni ile fotoğrafa aktaran Blender eklentisi. Blender 5.3 ve sonrası, Windows.

## Kurulum

1. Blender'ı açın, `kukla_studyosu-1.0.0.zip` dosyasını Blender penceresinin üstüne sürükleyip bırakın ve onaylayın.
2. 3B görünümde `N` tuşuna basın, sağdaki **Kukla** sekmesine tıklayın.

Eklenti kişi algılama kitaplığını kendi klasörüne açar. Blender'ın Python'una ve bilgisayardaki Python'a dokunmaz.

## Kullanım

**1. Fotoğraf.** *Fotoğraf seç* ile fotoğrafı açın. Süreyi 3–10 saniye arasında seçin; Kling daha kısasını kabul etmez.

**2. Kişiler.** *Kişileri algıla* her kişiye bir manken yerleştirir (yaklaşık 10 saniye). Bulunamayan kişi için *Elle ekle* kullanın.

- *Taşı*: mankenin başı fare imlecini izler. Tıklayınca yerine oturur, `Esc` vazgeçer.
- *Öne* / *Arkaya*: fotoğraftaki yerini bozmadan kimin önde duracağını ayarlar.
- *Boy*, *Baş boyu*, *Kadın beden*, *Kilo*: mankeni fotoğraftaki kişiye benzetir.
- Tanım kutusuna "red hat" gibi kısa bir İngilizce tarif yazarsanız yapay zekâ kişileri daha iyi ayırt eder.

**3. Hareket.** Zaman çizgisinde bir kareye gelip hareket düğmesine basın; hareket o kareden başlar.

- Baş ve gövde halkalarına tıklayın. Sağa, sola, yukarı ya da aşağı çevirmek için `R` tuşuna iki kez basıp fareyi oynatın; yana yatırmak için bir kez basın. Tıklayınca durur.
- Halkalarda ve yüz kaydıraçlarında yaptığınız değişiklik bulunduğunuz kareye kendiliğinden kaydedilir (Blender'ın otomatik kayıt düğmesi açılır). *Duruşu kaydet* bütün duruşu parmaklarla birlikte o kareye sabitler.
- Aynı yere yeni bir hareket eklerseniz sürmekte olan eskisi orada kesilir, daha sonra başlayanlar kalır.
- *Canlı kayıt*: seçili halkayı fareyle oynatırsınız, hareketiniz kaydedilir. Tıklama bitirir, `Esc` vazgeçer.
- *Eli sabitle*: gövde oynarken el masada ya da birinin omzunda kalır.
- *Canlılık ekle*: hafif nefes ve göz kırpma.

Görünüm kayar da fotoğraf kaybolursa 1. bölümdeki *Fotoğraf görünümüne dön* düğmesine basın.

**4. Yapay zekâ videosu.** İki yol var.

*Kling (elle yükleme).* *Kling paketini hazırla* üç dosya yazar: fotoğraf, `hareket.mp4`, `istem.txt`. Bunları kling.ai'de kendi hesabınıza yükleyin:

- Fotoğrafta **tek kişi** varsa: Motion Control.
- **Birden çok kişi** varsa: Omni (çoklu referans). Motion Control yalnız en büyük kişiyi oynatır.

*Google Omni (Google Cloud hesabınızdan, ücretli).* *Omni ile üret* fotoğrafı, manken videosunu ve istemi Google'a gönderir, gelen videoyu fotoğrafın klasörüne `omni.mp4` adıyla indirir. Bir kez yapılması gerekenler:

1. Google Cloud aracını (`gcloud`) kurun ve komut satırında `gcloud auth login` ile giriş yapın.
2. Faturalandırması açık bir projede *Vertex AI API*'yi etkinleştirin.
3. Blender'da *Edit › Preferences › System › Network › Allow Online Access* seçeneğini açın.

Her üretimden önce tahmini ücret gösterilir ve onayınız istenir. 5 saniyelik 720p video yaklaşık 0,39 dolardır (Aralık 2026 liste fiyatı, vergi hariç). İnternet kesilir ya da Blender kapanırsa aynı düğme, başlamış üretimin sonucunu yeniden ücret almadan getirir. Google sonucu en çok 7 gün saklar; eklenti videoyu indirince Google'daki kopyayı siler.

**5. Karşılaştırma videosu.** Kling'den indirdiğiniz videoyu seçin ya da *Omni videosuyla birleştir*'e basın. Üstte sonuç, altta Blender görüntüsü olan 1080×1916 dikey video hazırlanır.

## Bilmeniz gerekenler

- Yan dönmüş, başkasının arkasında kalan ya da kadrajdan taşan kişiler yanlış yerleşebilir; elle düzeltin.
- Mankenin gülümsemesi sonuca her zaman geçmez. Bu yüzden ifade isteme ayrıca yazılır.
- Omni hareketleri büyütebilir: bir denemede baş, mankenden iki üç kat fazla döndü. Baş hareketlerini küçük tutun. Hızlı hareketlerde Omni'nin videosunda hafif takılma olabilir.
- Kişi elinde bir şey tutuyorsa o eli sallatmayın; tuttuğu şey bozulabilir. Baş ve yüz hareketleri daha güvenlidir.
- Omni yalnız 16:9 ve 9:16 üretir. Başka orandaki fotoğraflar siyah kenarla gönderilir, sonuçta kenarlar kırpılır.
- Google, tanınmış kişileri ya da çocukları gösteren fotoğrafları reddedebilir.
- Kişi algılama bilgisayarınızda çalışır ve internete çıkamaz; içindeki kitaplığın Google'a kullanım istatistiği göndermesi engellenmiştir. Fotoğrafınız yalnız *Omni ile üret*'i onaylarsanız gönderilir.
- Fotoğraftaki gerçek kişilerin görüntüsünü kullanmak için izninizin olduğundan emin olun.

Kullanılan açık kaynaklı parçalar ve lisansları `lisanslar` klasöründedir.
