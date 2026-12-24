# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Arayüz dili. Kaynak metinler Türkçedir; İngilizceleri burada durur.

Panel adları, düğme ipuçları ve ayar adları Blender'a kayıt sırasında verilir; dil değişince sınıflar yeniden kaydedilir.
Durum iletileri sahnede hep Türkçe durur, arka planda çalışan betikler de Türkçe yazar; gösterilirken `ileti` ile çevrilirler.
"""

import ctypes
import functools
import re

import bpy

SECENEKLER = [("OTOMATIK", "Otomatik / Automatic", "Blender ya da Windows Türkçeyse Türkçe, değilse İngilizce"),
              ("TR", "Türkçe", "Arayüz Türkçe olsun"), ("EN", "English", "Arayüz İngilizce olsun")]

dil = "TR"
BAGLAM = "Kukla"        # Blender'ın kendi çevirisi bu bağlamı tanımaz, eklentinin adlarına karışamaz

EN = {
    # paneller
    "Kukla": "Puppet",
    "1. Fotoğraf": "1. Photo",
    "2. Kişiler": "2. People",
    "3. Hareket": "3. Motion",
    "4. Yapay zekâ videosu": "4. AI video",
    "5. Karşılaştırma videosu": "5. Comparison video",
    "Blender ya da Windows Türkçeyse Türkçe, değilse İngilizce": "Turkish if Blender or Windows is in Turkish, otherwise English",
    "Arayüz Türkçe olsun": "Use Turkish for the interface",
    "Arayüz İngilizce olsun": "Use English for the interface",
    "Eklentinin arayüz dili": "Interface language of the add-on",

    # 1. fotoğraf
    "Fotoğraf seç": "Choose Photo",
    "Canlandırılacak fotoğrafı aç": "Open the photo to animate",
    "Fotoğraf görünümüne dön": "Back to Photo View",
    "Fotoğraf": "Photo",
    "Arkadaki fotoğrafın görünürlüğü": "Visibility of the photo in the background",
    "Görüş açısı": "Field of View",
    "Fotoğrafı çeken merceğin dikey görüş açısı. Emin değilseniz değiştirmeyin":
        "Vertical field of view of the lens that took the photo. Leave it as it is if you are not sure",
    "Süre (sn)": "Length (s)",
    "Kling 3 ile 10 saniye arasında hareket videosu ister": "Kling needs a motion video of 3 to 10 seconds",
    "Kare hızı": "Frame Rate",
    "Sinema": "Film",
    "Standart": "Standard",
    "Akıcı": "Smooth",
    "Fotoğraf dik çevrilemedi.": "The photo could not be rotated upright.",
    "Bu dosya fotoğraf olarak açılamadı.": "This file could not be opened as a photo.",

    # 2. kişiler
    "Kişi {i}": "Person {i}",
    "Kişileri algıla": "Detect People",
    "Yeniden algıla": "Detect Again",
    "Fotoğraftaki kişileri bul ve her birine bir manken yerleştir (var olan mankenlerin yerine geçer)":
        "Find the people in the photo and place a mannequin over each one (replaces the existing mannequins)",
    "Mankenler yenilensin mi?": "Replace the mannequins?",
    "Yenile": "Replace",
    "Şimdiki mankenler ve hareketleri silinip baştan yerleştirilecek.":
        "The current mannequins and their motion will be deleted and placed again.",
    "Önce fotoğraf seçin.": "Choose a photo first.",
    "Kişiler aranıyor": "Detecting people",
    "Elle ekle": "Add by Hand",
    "Manken ekle": "Add Mannequin",
    "Kadrajın ortasına yeni bir manken ekle": "Add a new mannequin in the middle of the frame",
    "Mankeni sil": "Delete Mannequin",
    "Seçili mankeni sil": "Delete the selected mannequin",
    "Mankeni seç": "Select Mannequin",
    "Bu mankeni seç": "Select this mannequin",
    "Taşı": "Move",
    "Mankeni taşı": "Move Mannequin",
    "Mankeni fareyle taşı: başı imleci izler. Tıklayınca yerine oturur, Esc vazgeçer":
        "Move the mannequin with the mouse: its head follows the cursor. Click to place it, Esc to cancel",
    "Taşıma: mankenin başı imleci izler.  Tıklama ya da Enter = bırak,  Esc = vazgeç":
        "Moving: the mannequin's head follows the cursor.  Click or Enter = place,  Esc = cancel",
    "Öne": "Forward",
    "Arkaya": "Back",
    "Derinlik": "Depth",
    "Mankeni öne ya da arkaya al. Fotoğraftaki yeri ve boyu değişmez":
        "Bring the mannequin forward or send it back. Its place and size in the photo do not change",
    "Oran": "Factor",
    "Boy": "Height",
    "Mankenin boyu. Yüz yerinde kalır": "Height of the mannequin. The face stays in place",
    "Baş boyu": "Head",
    "Başın gövdeye göre büyüklüğü": "Size of the head relative to the body",
    "Kadın beden": "Female Build",
    "Omuz, bel ve göğüs biçimini kadın bedenine yaklaştırır": "Shapes the shoulders, waist and chest towards a female build",
    "Kilo": "Weight",
    "Gövdeyi, kolları ve bacakları kalınlaştırır": "Makes the body, arms and legs thicker",
    "Halkalar": "Rings",
    "Baş, gövde, el ve ayak halkalarını göster": "Show the head, body, hand and foot rings",
    "Dirsek, diz": "Elbow, Knee",
    "Dirsek ve dizin baktığı yönü ayarlayan noktaları göster": "Show the points that set where the elbows and knees face",
    "Parmaklar": "Fingers",
    "Parmakları tek tek döndürmek için denetimlerini göster": "Show the controls for turning each finger",
    "Tanım": "Description",
    "Yapay zekânın kişiyi ayırt etmesi için kısa İngilizce tarif, örneğin: man with a red hat":
        "Short description in English that helps the AI tell this person apart, for example: man with a red hat",
    "ör. red hat": "e.g. red hat",

    # 3. hareket
    "Kime": "Apply To",
    "Seçili kişi": "Selected",
    "Yalnız seçili mankene uygula": "Apply to the selected mannequin only",
    "Herkes": "Everyone",
    "Bütün mankenlere uygula": "Apply to all mannequins",
    "Kameraya bak": "Look at Camera",
    "Başını, gerekirse gövdesini de kameraya çevirir": "Turns the head, and the body if needed, towards the camera",
    "Gülümse": "Smile",
    "Dişleri görünen bir gülümseme": "A smile that shows the teeth",
    "Sağ el salla": "Wave Right",
    "Kişinin kendi sağ elini kaldırıp sallar": "Raises and waves the person's own right hand",
    "Sol el salla": "Wave Left",
    "Kişinin kendi sol elini kaldırıp sallar": "Raises and waves the person's own left hand",
    "Evet": "Nod Yes",
    "Başını aşağı yukarı sallar": "Nods the head up and down",
    "Hayır": "Shake No",
    "Başını iki yana sallar": "Shakes the head from side to side",
    "Göz kırp": "Blink",
    "İki gözünü kapatıp açar": "Closes and opens both eyes",
    "Tek göz kırp": "Wink",
    "Sol gözünü kırpar": "Winks with the left eye",
    "Şaşır": "Surprise",
    "Kaşlarını kaldırıp ağzını aralar": "Raises the eyebrows and opens the mouth a little",
    "Yüzü gevşet": "Relax Face",
    "Yüz ifadesini sıfırlar": "Resets the facial expression",
    "Fotoğraf duruşu": "Photo Pose",
    "İlk karedeki duruşa geri döner": "Returns to the pose in the first frame",
    "Hareket": "Motion",
    "Hareket ekle": "Add Motion",
    "Hareketi zaman çizgisindeki kareden başlat": "Start the motion at the current frame of the timeline",
    "{hareket}. Zaman çizgisindeki kareden başlar": "{hareket}. Starts at the current frame of the timeline",
    "Hareketin sonu videonun süresini aşıyor. Süreyi uzatın ya da daha önceki bir kareden başlatın.":
        "The motion ends after the video does. Make the video longer or start from an earlier frame.",
    "Canlılık ekle": "Add Liveliness",
    "Hafif nefes alma ve doğal göz kırpma ekle": "Add light breathing and natural blinking",
    "Geçiş (sn)": "Transition (s)",
    "Hazır hareketlerin geçiş süresi": "Transition time of the ready-made motions",
    "Yüz ve kayıt için bir manken seçin.": "Select a mannequin for face and recording.",
    "Baş": "Head",
    "Gövde": "Body",
    "Sağ el": "R Hand",
    "Sol el": "L Hand",
    "Çevirmek: R, R    Yana yatırmak: R": "Turn: R, R    Tilt: R",
    "Canlı kayıt": "Live Recording",
    "Kukla oynatır gibi: kayıt boyunca fareyi hareket ettir, seçili halka onu izlesin":
        "Like working a puppet: move the mouse while recording and the selected ring follows it",
    "Kayıt: fareyi oynatın.  Tıklama ya da Enter = bitir,  Esc = vazgeç":
        "Recording: move the mouse.  Click or Enter = finish,  Esc = cancel",
    "Eli sabitle": "Pin Hand",
    "Sağ eli sabitle": "Pin R Hand",
    "Sol eli sabitle": "Pin L Hand",
    "Eli olduğu yerde tut (masada, birinin omzunda) ya da yeniden gövdeyle birlikte hareket ettir":
        "Keep the hand where it is (on a table, on someone's shoulder) or let it move with the body again",
    "Gülümseme": "Smile Amount",
    "Dişler": "Teeth",
    "Ağız": "Mouth Open",
    "Dudak büz": "Pucker Lips",
    "Kaş kaldır": "Raise Brows",
    "Kaş çat": "Frown",
    "Üzgün": "Sad",
    "Göz kıs": "Squint",
    "Sağ göz": "Right Eye",
    "Sol göz": "Left Eye",
    "Bakış yatay": "Gaze Horizontal",
    "Bakış dikey": "Gaze Vertical",
    "Duruşu kaydet": "Save Pose",
    "Mankenin şu anki bütün duruşunu, parmaklarını ve ifadesini bu kareye sabitle":
        "Save the mannequin's whole current pose, fingers and expression at this frame",
    "Hareketleri sil": "Clear Motion",
    "Hareketleri sil, fotoğraftaki duruş kalsın": "Delete the motion and keep the pose from the photo",
    "Videodan aktar": "From Video",
    "Bir videodaki kişinin baş ve yüz hareketini seçili mankene aktar. Zaman çizgisindeki kareden başlar.\n"
    "Video bilgisayarınızda okunur, hiçbir yere gönderilmez":
        "Transfer the head and face motion of a person in a video to the selected mannequin. Starts at the current frame.\n"
        "The video is read on your computer and is not sent anywhere",
    "Videoda başlangıç (sn)": "Start in Video (s)",
    "Videonun başındaki bu kadar saniye atlanır": "Skips this many seconds at the start of the video",
    "Baş yönü": "Head Direction",
    "Şimdiki duruştan": "From Current Pose",
    "Manken şimdiki duruşundan başlar, videodaki kişi ne kadar dönerse o kadar döner":
        "The mannequin starts from its current pose and turns as much as the person in the video turns",
    "Videodaki gibi": "As in the Video",
    "Videodaki kişi kameraya bakınca manken de kameraya bakar":
        "The mannequin looks at the camera when the person in the video looks at the camera",
    "Sağı solu çevir": "Swap Left and Right",
    "Video ayna gibi çekilmişse ya da manken öteki yana dönsün istiyorsanız açın":
        "Turn this on if the video is mirrored or if you want the mannequin to turn the other way",
    "Önce bir manken seçin.": "Select a mannequin first.",
    "Sahnede kamera yok.": "There is no camera in the scene.",
    "Zaman çizgisinde yer kalmadı. Hareketin başlayacağı daha önceki bir kareye gidin.":
        "No room left on the timeline. Go to an earlier frame where the motion should start.",
    "Video bulunamadı.": "The video was not found.",
    "Videodaki hareket okunuyor": "Reading motion from video",

    # 4. yapay zekâ videosu
    "Klasör": "Folder",
    "Boş bırakılırsa Videolar › Kukla Stüdyosu": "If left empty: Videos › Kukla Stüdyosu",
    "Kling paketini hazırla": "Prepare Kling Package",
    "Kling'e yüklenecek fotoğrafı, hareket videosunu ve istemi hazırla":
        "Prepare the photo, the motion video and the prompt to upload to Kling",
    "Hareket videosu çiziliyor": "Rendering motion video",
    "Çıktı klasörüne yazılamadı: {e}": "Could not write to the output folder: {e}",
    "Kling'de {bolum} bölümünü açın. Fotoğrafı görsel, hareket videosunu referans video olarak yükleyip istemi yapıştırın.":
        "Open {bolum} in Kling. Upload the photo as the image and the motion video as the reference video, then paste the prompt.",
    "Omni (çoklu referans)": "Omni (multi-reference)",
    "İstemi kopyala": "Copy Prompt",
    "İstem metnini panoya kopyala": "Copy the prompt text to the clipboard",
    "İstem kopyalandı.": "Prompt copied.",
    "Klasörü aç": "Open Folder",
    "Kling'i aç": "Open Kling",
    "Aç": "Open",
    "Dosyayı ya da klasörü aç": "Open the file or folder",
    "Bulunamadı; silinmiş ya da taşınmış olabilir.": "Not found; it may have been deleted or moved.",
    "Durdur": "Stop",
    "Süren işi durdur": "Stop the running job",
    "İptal ediliyor": "Cancelling",
    "{ad}… %{oran}": "{ad}… {oran}%",
    "Başka bir iş sürüyor. Bitmesini bekleyin ya da durdurun.": "Another job is running. Wait for it to finish or stop it.",
    "Google Omni ile doğrudan üretim için Blender'ın internet erişimine izin verin (Allow Online Access).":
        "To generate directly with Google Omni, let Blender use the internet (Allow Online Access).",
    "İzin ayarını aç": "Open Access Setting",
    "Omni videosunu aç": "Open Omni Video",
    "Omni ile üret (ücretli)": "Generate with Omni (Paid)",
    "Fotoğrafı ve hareket videosunu Google'ın Omni modeline gönderip videoyu üret. Önce ücreti gösterip onayınızı ister":
        "Send the photo and the motion video to Google's Omni model and generate the video. Shows the price and asks for your approval first",
    "Onu bırak, yeni üretim başlat (ücretli)": "Drop it and start a new generation (paid)",
    "Google Omni ile üretim": "Generate with Google Omni",
    "Başlat": "Start",
    "Çıktı klasörü açılamadı: {e}": "The output folder could not be opened: {e}",
    "Bu fotoğraf için başlatılmış bir üretim var.": "A generation has already been started for this photo.",
    "Başlat'a basınca onun sonucu alınır, yeniden ücret alınmaz.": "Start fetches its result; you are not charged again.",
    "Google projesi": "Google Project",
    "Ücretin yazılacağı projenin kimliği (Project ID)": "ID of the project that will be billed (Project ID)",
    "Çözünürlük": "Resolution",
    "Ucuz deneme": "Cheap trial",
    "Yüksek": "High",
    "Tahmini ücret: {dolar} dolar + vergi ({sure} saniye, {cozunurluk})": "Estimated price: ${dolar} + tax ({sure} seconds, {cozunurluk})",
    "Google Cloud faturanıza yansır; sonucu beğenmeseniz de ücretlidir.":
        "Charged to your Google Cloud bill, even if you do not like the result.",
    "Google'a gönderilecekler: fotoğraf, manken videosu, istem metni.": "Sent to Google: the photo, the mannequin video, the prompt.",
    "Google tanınmış kişileri ve çocukları içeren fotoğrafları reddedebilir.":
        "Google may reject photos that show well-known people or children.",
    "Üç ve daha çok kişide yüz benzerliği bozulabilir.": "With three or more people, faces may lose their likeness.",
    "Ücretli üretim yalnız onay penceresinden başlatılır.": "Paid generation can only be started from the approval window.",
    "Google Cloud proje kimliğini yazın, örneğin: video-projem-123456": "Enter the Google Cloud project ID, for example: my-video-project-123456",
    "Dosyalar yazılamadı: {e}": "The files could not be written: {e}",
    "Omni video üretiyor": "Omni is generating the video",
    "Video kırpılıyor": "Cropping video",

    # 5. karşılaştırma videosu
    "Üst": "Top",
    "Alt": "Bottom",
    "Üst yazı": "Top Caption",
    "Alt yazı": "Bottom Caption",
    "Motion Transfer (Hareket aktarımı) / AI sonucu": "Motion Transfer / AI result",
    "Blender (3B Modelleme ve İskeletlendirme)": "Blender (3D Modeling and Rigging)",
    "“Yapay zekâ ile üretilmiştir” notu": "“AI-generated” note",
    "Üst görüntü yapay zekâ ile üretilmiştir.": "The top video is AI-generated.",
    "Görüntü çizilirken Blender yarım dakika kadar yanıt vermez.":
        "Blender does not respond for about half a minute while rendering the view.",
    "Kling sonucunu seç": "Choose Kling Result",
    "Kling sonucunu seç ve birleştir": "Choose Kling Result and Combine",
    "Kling'den indirdiğiniz videoyu seçin; Blender görüntüsüyle alt alta birleştirilir":
        "Choose the video you downloaded from Kling; it is stacked above the Blender view",
    "Omni videosuyla birleştir": "Combine with Omni Video",
    "Videoyu aç": "Open Video",
    "Önce bir manken ekleyin.": "Add a mannequin first.",
    "Önce bir 3B görünüm açın.": "Open a 3D viewport first.",
    "Blender görüntüsü çizilemedi: {e}": "The Blender view could not be rendered: {e}",
    "Karşılaştırma hazırlanıyor": "Preparing comparison",
}

# Durum kutusunun ve arka plandaki betiklerin iletileri. Bir iletide birkaçı art arda gelebilir; {…} dosya adı gibi değişen bölümdür.
ILETI_EN = {
    # paneldeki durum kutusu
    "Mankenler önceki fotoğrafa ait. “Yeniden algıla” ile yenileyin.":
        "The mannequins belong to the previous photo. Use “Detect Again” to replace them.",
    "Bu sırada fotoğraf ya da sahne değişti. Kişileri yeniden algılayın.":
        "The photo or scene changed in the meantime. Detect the people again.",
    "Kişi algılama tamamlanamadı.": "People could not be detected.",
    "{adet} kişi yerleştirildi.": "People placed: {adet}.",
    "Kişi bulunamadı. Mankeni elle ekleyebilirsiniz.": "No people found. You can add a mannequin by hand.",
    "Elle düzeltilmeli: {adlar}.": "Needs correcting by hand: {adlar}.",
    "Videodan hareket okunamadı.": "Motion could not be read from the video.",
    "Bu sırada manken, sahne ya da kare hızı değişti. Videoyu yeniden aktarın.":
        "The mannequin, scene or frame rate changed in the meantime. Transfer the video again.",
    "Hareket mankene aktarılamadı. Yarım kaldıysa Ctrl+Z ile geri alın.":
        "The motion could not be transferred to the mannequin. If it was left half done, undo it with Ctrl+Z.",
    "{kisi}: videodan {saniye} saniyelik hareket aktarıldı.": "{kisi}: {saniye} seconds of motion transferred from the video.",
    "Yüz videonun %{oran} kadarında iyi görünmedi, oraları kontrol edin.":
        "The face was not clearly visible in about {oran}% of the video; check those parts.",
    "hareket.mp4 yazılamadı; dosya başka bir programda açık olabilir.":
        "hareket.mp4 could not be written; the file may be open in another program.",
    "Kling paketi hazır.": "The Kling package is ready.",
    "Hareket videosu çizilemedi.": "The motion video could not be rendered.",
    "Durduruldu.": "Stopped.",
    "Hareket videosu çizilemedi. Google'a bir şey gönderilmedi.": "The motion video could not be rendered. Nothing was sent to Google.",
    "Hareket videosu yazılamadı. Google'a bir şey gönderilmedi.": "The motion video could not be written. Nothing was sent to Google.",
    "Omni üretimi tamamlanamadı.": "The Omni generation could not be completed.",
    "Siyah kenarları kırpılamadı.": "Its black borders could not be cropped.",
    "Yeri: {hedef}": "Location: {hedef}",
    "Karşılaştırma videosu hazır.": "The comparison video is ready.",

    # ortak, kişi algılama, videodan aktarma
    "Python paketi eksik: {x}": "Python package missing: {x}",
    "Algılama başarısız: ": "Detection failed: ",
    "model dosyası yok: ": "model file missing: ",
    "girdi .npy olarak okunamadı: ": "input could not be read as .npy: ",
    "girdi uint8 RGB HxWx3 dizisi değil": "input is not a uint8 RGB HxWx3 array",
    "ağ erişimi kapatılamadı": "network access could not be blocked",
    "Videodan hareket okunamadı: ": "Motion could not be read from the video: ",
    "bu dosya video olarak açılamadı": "this file could not be opened as a video",
    "video çok kısa": "the video is too short",
    "video {n} saniye sürüyor, seçilen başlangıçtan sonra yeterli görüntü kalmıyor":
        "the video is {n} seconds long, which leaves too little footage after the chosen start",
    "yüz bulunamadı. Yüzün yakından ve önden göründüğü bir video seçin":
        "no face found. Choose a video that shows the face close up and from the front",
    # karşılaştırma, kırpma
    "Karşılaştırma videosu oluşturulamadı.": "The comparison video could not be created.",
    "Video yüksekliği {n} pencere için çok küçük: ": "Video height is too small for {n} windows: ",
    "Video bulunamadı: ": "Video not found: ",
    "Video okunamadı: ": "Video could not be read: ",
    "Dosya yazılamadı, başka bir programda açık olabilir: ": "The file could not be written; it may be open in another program: ",
    "Komut satırı seçenekleri geçersiz: ": "Invalid command line options: ",
    "Omni'nin gönderdiği video okunamadı: ": "The video sent by Omni could not be read: ",
    # Google Omni
    "Aynı düğmeyle sonucu ücretsiz geri alabilirsiniz.": "You can fetch the result with the same button at no extra charge.",
    "Google Cloud aracı (gcloud) bu bilgisayarda bulunamadı. cloud.google.com/sdk adresinden kurun.":
        "The Google Cloud CLI (gcloud) was not found on this computer. Install it from cloud.google.com/sdk.",
    "Google Cloud oturumu açık değil. Komut satırında bir kez “gcloud auth login” çalıştırın.":
        "You are not signed in to Google Cloud. Run “gcloud auth login” once on the command line.",
    "Bu Google Cloud projesinde faturalandırma açık değil.": "Billing is not enabled for this Google Cloud project.",
    "Bu projede Vertex AI API kapalı. Google Cloud konsolunda “Vertex AI API”yi etkinleştirin.":
        "The Vertex AI API is off in this project. Enable “Vertex AI API” in the Google Cloud console.",
    "Google isteği kabul etmedi.": "Google did not accept the request.",
    "Google Cloud oturumu geçersiz. “gcloud auth login” ile yeniden giriş yapın.":
        "Your Google Cloud sign-in is not valid. Sign in again with “gcloud auth login”.",
    "Bu hesabın bu projede Vertex AI kullanma yetkisi yok.": "This account is not allowed to use Vertex AI in this project.",
    "Proje, model ya da üretim bulunamadı.": "The project, model or generation was not found.",
    "Google Cloud kotanız doldu; biraz sonra yeniden deneyin.": "Your Google Cloud quota is used up; try again a little later.",
    "Google hata verdi ({n}).": "Google returned an error ({n}).",
    "Google'ın iletisi: ": "Google's message: ",
    "Üretim başlamadan durduruldu; ücret oluşmadı.": "Stopped before the generation started; nothing was charged.",
    "Üretim başlamış olabilir; yeniden denemeden önce Google Cloud'daki kullanımınıza bakın.":
        "The generation may have started; check your usage in Google Cloud before trying again.",
    "Google'dan geçerli bir yanıt gelmedi. Üretim başlamış ve ücretlendirilmiş olabilir; yeniden denemeden önce Google Cloud'daki kullanımınıza bakın.":
        "Google did not send a valid reply. The generation may have started and been charged; check your usage in Google Cloud before trying again.",
    "İnternet bağlantısı kesildi; üretim Google'da sürüyor olabilir.":
        "The internet connection was lost; the generation may still be running at Google.",
    "Üretim yarım saatte bitmedi.": "The generation did not finish within half an hour.",
    "İptal isteği Google'a ulaşmadı; üretim sürüyor ve ücretlendiriliyor olabilir.":
        "The cancel request did not reach Google; the generation may still be running and being charged.",
    "Üretim iptal edildi. Google o ana kadar üretilen bölümü ücretlendirebilir.":
        "The generation was cancelled. Google may charge for the part generated so far.",
    "Google video üretmedi. Tanınmış kişileri, çocukları ya da uygunsuz bulduğu görüntüleri reddedebilir.":
        "Google did not generate a video. It may reject well-known people, children or images it finds inappropriate.",
    "Google bu üretimi artık saklamıyor (en çok 7 gün tutar).": "Google no longer stores this generation (it keeps them for up to 7 days).",
    "Omni videosu hazır.": "The Omni video is ready.",
    "Google'ın bildirdiği kullanıma göre yaklaşık {n} dolar.": "About ${n}, based on the usage reported by Google.",
    "Google'daki kopya silinemedi; en geç 7 gün sonra kendiliğinden silinir.":
        "The copy at Google could not be deleted; it is deleted automatically within 7 days.",
    "Google'a bağlanılamadı ya da dosya yazılamadı: ": "Could not connect to Google or write the file: ",
}


def T(metin, **deger):
    """Metnin arayüz dilindeki karşılığı; {ad} yerlerine değerler yazılır."""
    if dil == "EN":
        metin = EN.get(metin, metin)
    return metin.format(**deger) if deger else metin


def sayi(x, basamak):
    """Ondalık sayı: Türkçede virgüllü, İngilizcede noktalı."""
    metin = f"{x:.{basamak}f}"
    return metin if dil == "EN" else metin.replace(".", ",")


DESEN = {"n": r"[\d.,]+", "saniye": r"[\d.,]+", "oran": r"\d+", "adet": r"\d+", "x": r"[\w.]+", "kisi": r".+?", "adlar": r".+?", "hedef": r".+"}


def _kalip(tr):
    parcalar = re.split(r"\{(\w+)\}", tr)
    return re.compile("".join(f"(?P<{p}>{DESEN[p]})" if i % 2 else re.escape(p) for i, p in enumerate(parcalar)))


KALIPLAR = [(_kalip(tr), en) for tr, en in sorted(ILETI_EN.items(), key=lambda x: -len(x[0]))]


@functools.lru_cache(64)
def _ingilizce(metin):
    for desen, en in KALIPLAR:
        metin = desen.sub(lambda m, en=en: en.format(**{k: v.replace(",", ".") if k in ("n", "saniye") else v
                                                        for k, v in m.groupdict().items()}), metin)
    return metin


def ileti(metin):
    """Türkçe durum iletisinin arayüz dilindeki karşılığı; tanımadığı bölümleri olduğu gibi bırakır."""
    return _ingilizce(metin) if dil == "EN" else metin


# ------------------------------------------------------------------ kayıt
def ozellik(p):
    """bpy.props özelliğinin adı, açıklaması, seçenekleri ve yazı varsayılanı çevrilmiş kopyası."""
    k = dict(p.keywords)
    for ad in ("name", "description", "default"):
        if isinstance(k.get(ad), str) and not (ad == "default" and "items" in k):
            k[ad] = T(k[ad])
    if "items" in k:
        k["items"] = [(kimlik, T(ad), T(aciklama)) for kimlik, ad, aciklama in k["items"]]
    return p.function(**k, translation_context=BAGLAM)


_asil = {}


def sinif_kaydet(s):
    """Sınıfı arayüz dilindeki metinleriyle kaydeder. Türkçe asılları saklanır; dil her değiştiğinde onlardan çevrilir."""
    if s not in _asil:
        _asil[s] = ({ad: getattr(s, ad) for ad in ("bl_label", "bl_category") if isinstance(getattr(s, ad, None), str)},
                    s.__doc__ if issubclass(s, bpy.types.Operator) else None, dict(s.__dict__.get("__annotations__", {})))
    metinler, aciklama, ozellikler = _asil[s]
    for ad, metin in metinler.items():
        setattr(s, ad, T(metin))
    if issubclass(s, (bpy.types.Operator, bpy.types.Panel)):
        s.bl_translation_context = BAGLAM
    if aciklama:
        s.bl_description = T(aciklama)
    for ad, p in ozellikler.items():
        s.__annotations__[ad] = ozellik(p)
    bpy.utils.register_class(s)


def _otomatik():
    if (bpy.app.translations.locale or "").startswith("tr"):
        return "TR"
    try:
        k = ctypes.windll.kernel32
        turkce = 0x1f in (k.GetUserDefaultUILanguage() & 0x3ff, k.GetUserDefaultLCID() & 0x3ff)
    except (AttributeError, OSError):
        turkce = False
    return "TR" if turkce else "EN"


def dili_sec(secim):
    global dil
    dil = secim if secim in ("TR", "EN") else _otomatik()
