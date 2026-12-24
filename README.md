**Türkçe** | [English](README.en.md)

# Kukla Stüdyosu

Fotoğraftaki kişilerin yerine 3B mankenler koyan, onları kukla gibi oynatan ve hareketi yapay zekâyla fotoğrafa aktaran Blender eklentisi.

[![Önce fotoğraf, ortada Blender'daki manken, sağda hareketli sonuç](gorsel/once-sonra.webp)](gorsel/once-sonra.mp4)

*Solda yapay zekâ ile üretilmiş fotoğraf, ortada Blender'daki manken, sağda Gemini Omni'nin sonucu.*

1. Fotoğrafı açarsınız; eklenti kişileri algılar ve her birine bir manken yerleştirir.
2. Mankenleri hazır hareketlerle, halkalarla ya da fareyle canlı kaydederek oynatırsınız. Bir videodaki baş ve yüz hareketini de mankene aktarabilirsiniz.
3. Hareketi Kling'e elle yüklersiniz ya da kendi Google Cloud hesabınızdan Gemini Omni ile üretirsiniz (ücretli).
4. Eklenti, üstte sonuç ve altta Blender görüntüsü olan dikey bir karşılaştırma videosu hazırlar.

## Gerekenler

- Windows (64 bit)
- Blender 5.3 veya sonrası

Arayüz Türkçe ve İngilizcedir. Blender ya da Windows Türkçeyse Türkçe açılır; dili ilk bölümün başlığındaki **TR** / **EN** menüsünden değiştirebilirsiniz.

## Kurulum

1. [Sürümler](../../releases) sayfasından `kukla_studyosu-1.2.0.zip` dosyasını indirin.
2. Dosyayı Blender penceresinin üstüne sürükleyip bırakın ve onaylayın.
3. 3B görünümde `N` tuşuna basın, sağdaki **Kukla** sekmesine tıklayın.

Kullanım, Google Cloud ayarı ve bilinen sınırlar: [kullanım kılavuzu](kukla_studyosu/BENIOKU.md).

## Videodan hareket aktarma

Hareketi elle canlandırmak yerine kendiniz oynayıp telefonla ya da web kamerasıyla çekebilirsiniz.

1. Mankeni seçin ve zaman çizgisinde hareketin başlayacağı kareye gelin.
2. *Videodan aktar* düğmesine basıp videoyu seçin.
3. Manken videodaki kişinin baş dönüşünü, gülümsemesini, ağzını, kaşlarını, göz kırpmasını ve bakışını yapar.

- Gövde, kollar ve eller aktarılmaz; onlar için hazır hareketleri ve *Canlı kayıt*'ı kullanın.
- Videoda birden çok kişi varsa yüzü en büyük görünen kişi izlenir.
- Baş yaklaşık 45 dereceden fazla dönünce yön tahminle bulunur, yüz ifadesi okunmaz.

## Gizlilik

Kişi algılama ve videodan hareket okuma bilgisayarınızda çalışır. Fotoğraf yalnız *Omni ile üret* düğmesini onaylarsanız Google'a gönderilir; hareket aldığınız video hiçbir yere gönderilmez. Gerçek kişilerin görüntüsünü kullanmak için izninizin olduğundan emin olun.

## Geliştirme

| Yol | İçerik |
|---|---|
| `kukla_studyosu/` | Eklentinin kaynağı, modeller ve kitaplıklar |
| `yapim/varlik_uret.py` | `varlik/kukla.blend` mankenini [Google GNM](https://github.com/google/GNM) verisinden üretir |

Kurulum dosyasını derlemek için:

```
blender --command extension build --source-dir kukla_studyosu
```

## Lisans

Telif hakkı © 2026 hasanimer. Eklentinin kodu [GPL-3.0-or-later](LICENSE) lisanslıdır. İçindeki GNM, MediaPipe, Abseil, FlatBuffers ve Syne parçalarının lisansları [burada](kukla_studyosu/lisanslar/BILDIRIM.md).
