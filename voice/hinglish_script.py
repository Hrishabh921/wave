"""Tier 65: Hinglish written in Devanagari, for the cloned voice.

XTTS-v2 (the cloned voice) reads Hindi well from Devanagari, and romanized
Hindi badly in either of its modes. Measured with Whisper listening to the
clone (made-up sentences, 2026-12-01):

- "आज मौसम बहुत अच्छा है, चलो बाहर घूमने चलते हैं।" as "hi": heard back
  almost word for word (Hindi, 95%);
- the same sentence romanized ("Aaj mausam bahut accha hai...") as "en" -
  what Wave did - was heard as Armenian; as "hi", half the words came out
  wrong;
- English words in a Hindi sentence: in Devanagari they were said right
  ("रिमाइंडर सेट", "व्हाट्सऐप पर मैसेज"); left in Latin letters the Hindi voice
  read them letter by letter ("message" -> "missage", "set" -> "sep").

So a Hinglish sentence is written in Devanagari before the clone says it -
known words from the table below, anything else by sound - and only for
speech: the chat still shows Hinglish.
"""
import re

# Hindi words (with their usual spellings) and the English words Hinglish
# uses, as Hindi speakers say them.
_TABLE = """
main mai=मैं | mein me=में | hum ham=हम | tum=तुम | aap=आप | tu=तू | woh wo vo voh=वो | yeh ye yah=ये
mujhe=मुझे | mujhko=मुझको | mujhse=मुझसे | tujhe=तुझे | tujhse=तुझसे | tumhe tumhein=तुम्हें | tumko=तुमको
tumse=तुमसे | aapko=आपको | aapse=आपसे | usko=उसको | use=उसे | usse=उससे | isko=इसको | ise=इसे | isse=इससे
unko=उनको | unhe unhein=उन्हें | unse=उनसे | inko=इनको | inhe=इन्हें | hamein humein hume hamen=हमें
hamko humko=हमको | hamse humse=हमसे | mera=मेरा | meri=मेरी | mere=मेरे | tera=तेरा | teri=तेरी | tere=तेरे
tumhara=तुम्हारा | tumhari=तुम्हारी | tumhare=तुम्हारे | aapka=आपका | aapki=आपकी | aapke=आपके
hamara humara=हमारा | hamari humari=हमारी | hamare humare=हमारे | uska=उसका | uski=उसकी | uske=उसके
unka=उनका | unki=उनकी | unke=उनके | iska=इसका | iski=इसकी | iske=इसके | inka=इनका | inki=इनकी | inke=इनके
apna=अपना | apni=अपनी | apne=अपने | khud=ख़ुद | koi=कोई | kuch kuchh=कुछ | sab=सब | sabhi=सभी | sabko=सबको
sabse=सबसे | kisi=किसी | kis=किस | kisko=किसको | kise=किसे | jo=जो | jise=जिसे | jisko=जिसको | jiska=जिसका
jab=जब | tab=तब | tabhi=तभी | jabhi=जभी | ab=अब | abhi abi=अभी | kabhi=कभी | sabhi=सभी | yahi=यही | wahi=वही
hai he=है | hain=हैं | hoon hun hu hoo=हूँ | ho=हो | tha=था | thi=थी | the=थे | hoga=होगा | hogi=होगी
honge=होंगे | hua=हुआ | hui=हुई | hue huye=हुए | hota=होता | hoti=होती | hote=होते | hona=होना | hone=होने
hokar=होकर | raha=रहा | rahi=रही | rahe=रहे | rahta rehta=रहता | rahti rehti=रहती | rahte rehte=रहते
rahna rehna=रहना | rahenge=रहेंगे | rahega=रहेगा | rahegi=रहेगी | rehne rahne=रहने
kar=कर | karo=करो | karna=करना | karne=करने | karke=करके | karte=करते | karta=करता | karti=करती
karunga=करूँगा | karungi=करूँगी | karenge=करेंगे | karega=करेगा | kiya=किया | kiye=किए | ki=की | kardo=करदो
karein karen=करें | kariye=करिए | kijiye kijie=कीजिए | karwa=करवा | karta=करता | karoon karun=करूँ
de=दे | do=दो | dena=देना | dedo=देदो | diya=दिया | diye=दिए | di=दी | dijiye=दीजिए | dunga=दूँगा
dungi=दूँगी | denge=देंगे | dega=देगा | degi=देगी | deta=देता | deti=देती | dete=देते | dene=देने
le=ले | lo=लो | lena=लेना | lelo=लेलो | liya=लिया | liye=लिए | li=ली | lunga=लूँगा | lungi=लूँगी
lenge=लेंगे | lega=लेगा | leta=लेता | leti=लेती | lete=लेते | lene=लेने | lijiye=लीजिए
ja jaa=जा | jao=जाओ | jana jaana=जाना | jaane jane=जाने | gaya gya=गया | gayi gyi gai=गई | gaye gye=गए
jaunga=जाऊँगा | jaungi=जाऊँगी | jayenge jaenge=जाएँगे | jayega jaega=जाएगा | jayegi jaegi=जाएगी
jata jaata=जाता | jati jaati=जाती | jate jaate=जाते | jaiye=जाइए | chala=चला | chali=चली | chale=चले
aa=आ | aao=आओ | aaiye aiye=आइए | aana ana=आना | aane=आने | aaya aya=आया | aayi ayi=आई | aaye aye=आए
aata ata=आता | aati ati=आती | aate ate=आते | aaunga aunga=आऊँगा | aayega=आएगा | aayegi=आएगी
bol=बोल | bolo=बोलो | bola=बोला | boli=बोली | bole=बोले | bolna=बोलना | boliye=बोलिए | bolta=बोलता
bata=बता | batao=बताओ | bataiye=बताइए | bataya=बताया | batana=बताना | batata=बताता | batati=बताती
bataunga=बताऊँगा | batayega=बताएगा | dekh=देख | dekho=देखो | dekha=देखा | dekhi=देखी | dekhna=देखना
dekhiye=देखिए | dekhte=देखते | sun=सुन | suno=सुनो | suna=सुना | suniye=सुनिए | sunna=सुनना | sunao=सुनाओ
chal=चल | chalo=चलो | chalna=चलना | chalte=चलते | chalti=चलती | chalta=चलता | chaliye=चलिए | chalao=चलाओ
samajh=समझ | samjho=समझो | samjha=समझा | samjhi=समझी | samajhna=समझना | samjhao=समझाओ
sakta=सकता | sakti=सकती | sakte=सकते | sako=सको | sakoge=सकोगे | sakenge=सकेंगे | sake=सके
chahiye chaahiye=चाहिए | chahta=चाहता | chahti=चाहती | chahte=चाहते | chaho=चाहो
mil=मिल | mila=मिला | mili=मिली | mile=मिले | milega=मिलेगा | milegi=मिलेगी | milna=मिलना | milte=मिलते
lag=लग | laga=लगा | lagi=लगी | lage=लगे | lagta=लगता | lagti=लगती | lagega=लगेगा | lagao=लगाओ
rakh=रख | rakho=रखो | rakha=रखा | rakhna=रखना | rakhiye=रखिए | bhej=भेज | bhejo=भेजो | bheja=भेजा
bhejna=भेजना | bhejiye=भेजिए | bhejunga=भेजूँगा | khol=खोल | kholo=खोलो | khola=खोला | kholna=खोलना
kholiye=खोलिए | band=बंद | likh=लिख | likho=लिखो | likha=लिखा | likhna=लिखना | padh=पढ़ | padho=पढ़ो
padha=पढ़ा | padhna=पढ़ना | soch=सोच | socho=सोचो | socha=सोचा | sochna=सोचना | pata=पता | yaad=याद
dila=दिला | dilana=दिलाना | dilaunga=दिलाऊँगा | dilau=दिलाऊँ | kha=खा | khana khaana=खाना | khaya=खाया
khao=खाओ | piya=पिया | pani paani=पानी | sona=सोना | soya=सोया | uth=उठ | utho=उठो | baith=बैठ
baitho=बैठो | ruk=रुक | ruko=रुको | ruka=रुका | rukiye=रुकिए | badhao=बढ़ाओ | badha=बढ़ा | ghatao=घटाओ
ghata=घटा | hatao=हटाओ | hata=हटा | lagaa=लगा | dhundh=ढूँढ | dhundho=ढूँढो | dhoondh=ढूँढ | khojo=खोजो
mat=मत | na=ना | nahi nahin nhi nahee=नहीं | haan han haa=हाँ | ji=जी | hanji haanji=हाँजी
kya kyaa kia=क्या | kyu kyun kyon kyo=क्यों | kaise kese=कैसे | kaisa=कैसा | kaisi=कैसी
kahan kahaan=कहाँ | kahin=कहीं | kab=कब | kaun kon=कौन | kitna=कितना | kitne=कितने | kitni=कितनी
kidhar=किधर | ka=का | ke=के | ko=को | se=से | par=पर | pe=पे | tak=तक | wala waala=वाला | wali waali=वाली
wale waale=वाले | saath sath=साथ | baad=बाद | pehle pahle=पहले | upar=ऊपर | neeche niche=नीचे
andar=अंदर | bahar baahar=बाहर | paas=पास | dur=दूर | aage=आगे | peeche piche=पीछे | beech=बीच
aur=और | lekin=लेकिन | magar=मगर | kyunki kyuki kyonki=क्योंकि | agar=अगर | to toh=तो | bhi=भी
ya=या | phir fir=फिर | ki=की | jaise=जैसे | waise=वैसे | aise=ऐसे | kaise=कैसे | isliye=इसलिए
aaj=आज | kal=कल | parso parson=परसों | subah=सुबह | shaam sham=शाम | raat=रात | din=दिन
dopahar dopehar=दोपहर | hafta=हफ़्ता | hafte=हफ़्ते | mahina=महीना | mahine=महीने | saal=साल
ghanta=घंटा | ghante=घंटे | baje=बजे | baj=बज | der=देर | jaldi=जल्दी | samay=समय | waqt=वक़्त
accha acha achha achchha=अच्छा | acchi achi achhi=अच्छी | acche ache achhe=अच्छे | bura=बुरा | buri=बुरी
bahut bohot bahot=बहुत | thoda=थोड़ा | thodi=थोड़ी | thode=थोड़े | zyada jyada=ज़्यादा | kam=कम
bada=बड़ा | badi=बड़ी | bade=बड़े | chhota chota=छोटा | chhoti choti=छोटी | chhote chote=छोटे
naya=नया | nayi=नई | naye=नए | purana=पुराना | purani=पुरानी | theek thik thek=ठीक | sahi=सही
galat=ग़लत | pakka=पक्का | sach=सच | saaf=साफ़ | garam garm=गरम | thanda=ठंडा | thandi=ठंडी
mausam=मौसम | khush=ख़ुश | pyaar pyar=प्यार | dost=दोस्त | ghar=घर | kaam=काम | baat=बात | log=लोग
cheez chiz=चीज़ | zaroor jaroor=ज़रूर | zarur jarur=ज़रूर | bilkul=बिल्कुल | shayad=शायद | sirf=सिर्फ़
bas=बस | wapas=वापस | ekdum=एकदम | thik=ठीक | pura poora=पूरा | puri poori=पूरी | sabkuch=सबकुछ
zarurat zaroorat=ज़रूरत | madad=मदद | sawal=सवाल | jawab=जवाब | naam=नाम | gaana gana=गाना | gaane=गाने
khabar=ख़बर | duniya=दुनिया | paisa=पैसा | paise=पैसे | rupaye rupay=रुपये | kitab=किताब | dawai=दवाई
ek=एक | teen=तीन | char chaar=चार | paanch panch=पाँच | chhe=छह | saat=सात | aath=आठ | nau=नौ | das=दस
namaste=नमस्ते | shukriya=शुक्रिया | dhanyavaad dhanyawad=धन्यवाद | alvida=अलविदा | swagat=स्वागत
yaar yar=यार | bhai=भाई | bhaiya=भैया | didi=दीदी | beta=बेटा | baccha bachcha=बच्चा | maa=माँ | papa=पापा
okay ok=ओके | sorry=सॉरी | please plz=प्लीज़ | thanks=थैंक्स | thank=थैंक | you=यू | hello=हेलो | bye=बाय
reminder=रिमाइंडर | reminders=रिमाइंडर्स | alarm=अलार्म | timer=टाइमर | set=सेट | message=मैसेज
messages=मैसेजेस | call=कॉल | phone=फ़ोन | app=ऐप | apps=ऐप्स | open=ओपन | close=क्लोज़ | volume=वॉल्यूम
music=म्यूज़िक | song=सॉन्ग | songs=सॉन्ग्स | video=वीडियो | youtube=यूट्यूब | chrome=क्रोम
whatsapp=व्हाट्सऐप | google=गूगल | file=फ़ाइल | files=फ़ाइलें | folder=फ़ोल्डर | screen=स्क्रीन
screenshot=स्क्रीनशॉट | battery=बैटरी | wifi=वाईफ़ाई | bluetooth=ब्लूटूथ | internet=इंटरनेट
system=सिस्टम | computer=कंप्यूटर | laptop=लैपटॉप | settings=सेटिंग्स | setting=सेटिंग | meeting=मीटिंग
busy=बिज़ी | free=फ़्री | help=हेल्प | problem=प्रॉब्लम | update=अपडेट | download=डाउनलोड
search=सर्च | news=न्यूज़ | weather=वेदर | temperature=टेम्परेचर | degree=डिग्री | office=ऑफ़िस
school=स्कूल | doctor=डॉक्टर | email=ईमेल | mail=मेल | note=नोट | notes=नोट्स | list=लिस्ट
calendar=कैलेंडर | event=इवेंट | task=टास्क | done=डन | good=गुड | morning=मॉर्निंग | night=नाइट
evening=ईवनिंग | birthday=बर्थडे | happy=हैप्पी | mode=मोड | light=लाइट | dark=डार्क
brightness=ब्राइटनेस | mute=म्यूट | unmute=अनम्यूट | play=प्ले | pause=पॉज़ | stop=स्टॉप
start=स्टार्ट | next=नेक्स्ट | check=चेक | confirm=कन्फ़र्म | cancel=कैंसल | sure=श्योर
actually=एक्चुअली | really=रियली | nice=नाइस | cool=कूल | super=सुपर | great=ग्रेट | best=बेस्ट
minute minutes=मिनट | second seconds=सेकंड | time=टाइम | date=डेट | today=टुडे | week=वीक
plan=प्लान | idea=आइडिया | type=टाइप | text=टेक्स्ट | link=लिंक | photo=फ़ोटो | camera=कैमरा
game=गेम | movie=मूवी | chat=चैट | online=ऑनलाइन | offline=ऑफ़लाइन | number=नंबर | password=पासवर्ड
account=अकाउंट | browser=ब्राउज़र | brave=ब्रेव | spotify=स्पॉटिफ़ाई | instagram=इंस्टाग्राम
wave=वेव | hey=हे | dear=डियर | sir=सर | madam=मैडम | boss=बॉस | team=टीम | project=प्रोजेक्ट
exam=एग्ज़ाम | class=क्लास | report=रिपोर्ट | ready=रेडी | late=लेट | fast=फ़ास्ट | slow=स्लो
full=फ़ुल | low=लो | high=हाई | up=अप | down=डाउन | on=ऑन | off=ऑफ़ | new=न्यू | old=ओल्ड
yahan yahaan=यहाँ | wahan wahaan=वहाँ | idhar=इधर | udhar=उधर | is iss=इस | us uss=उस | un=उन
ne=ने | maine=मैंने | aapne=आपने | tumne=तुमने | usne=उसने | humne hamne=हमने | unhone=उन्होंने | isne=इसने
jeena=जीना | jeene=जीने | maaf=माफ़ | baare=बारे | khata=खाता | bina=बिना | jaaye jaye=जाए | jee=जी
kholunga=खोलूँगा | jitna=जितना | utna=उतना | jitni=जितनी | utni=उतनी | jitne=जितने | utne=उतने
istemal istemaal=इस्तेमाल | sabun=साबुन | poochna puchna=पूछना | poocho pucho=पूछो | poocha pucha=पूछा
jankari jaankari=जानकारी | tarah=तरह | chaahte=चाहते | taaki=ताकि | sakun sakoon=सकूँ | safar=सफ़र
bheje=भेजे | hisaab hisab=हिसाब | alawa=अलावा | batayein bataye=बताएँ | takleef=तकलीफ़ | kaafi kafi=काफ़ी
dhyan dhyaan=ध्यान | khayal khyal=ख़याल | koshish=कोशिश | mushkil=मुश्किल | aasaan asaan=आसान
zindagi=ज़िंदगी | intezaar intezar=इंतज़ार | tayyar taiyar taiyaar=तैयार | khatam khatm=ख़त्म | shuru=शुरू
pehla=पहला | pehli=पहली | doosra dusra=दूसरा | doosri dusri=दूसरी | teesra=तीसरा | aakhri=आख़िरी
lagbhag=लगभग | turant=तुरंत | jhooth jhoot=झूठ | dil=दिल | jaan=जान | neend=नींद | sapna=सपना
kahani=कहानी | baarish barish=बारिश | dhoop=धूप | thand=ठंड | garmi=गर्मी | sardi=सर्दी | hawa=हवा
pyaari=प्यारी | pyaara=प्यारा | sundar=सुंदर | mazaa maza=मज़ा | mazedaar=मज़ेदार | gussa=ग़ुस्सा
dar=डर | chinta=चिंता | dukh=दुख | sukh=सुख | sehat=सेहत | dawa=दवा | bimaar=बीमार | aaram araam=आराम
samasya=समस्या | zaroori jaroori jaruri=ज़रूरी | mumkin=मुमकिन | shabd=शब्द | bhasha=भाषा | hindi=हिंदी
angrezi=अंग्रेज़ी | english=इंग्लिश | kitaab=किताब | dukaan dukan=दुकान | sach=सच | sachmuch=सचमुच
data=डेटा | percent=परसेंट | playing=प्लेइंग | detail=डिटेल | details=डिटेल्स | service=सर्विस
estimate=एस्टिमेट | virtual=वर्चुअल | got=गॉट | it=इट | scale=स्केल | solution=सॉल्यूशन | measure=मेज़र
negative=नेगेटिव | positive=पॉज़िटिव | neutral=न्यूट्रल | basic=बेसिक | base=बेस | chemistry=केमिस्ट्री
biology=बायोलॉजी | physics=फ़िज़िक्स | science=साइंस | daily=डेली | life=लाइफ़ | testing=टेस्टिंग
test=टेस्ट | water=वॉटर | common=कॉमन | example=एग्ज़ाम्पल | examples=एग्ज़ाम्पल्स | juice=जूस
interrupted=इंटरप्टेड | technical=टेक्निकल | glitch=ग्लिच | tour=टूर | distance=डिस्टेंस | miles=माइल्स
kilometer kilometre=किलोमीटर | convert=कन्वर्ट | route=रूट | travel=ट्रैवल | context=कॉन्टेक्स्ट
translation=ट्रांसलेशन | specific=स्पेसिफ़िक | feature=फ़ीचर | features=फ़ीचर्स | solve=सॉल्व
parcel=पार्सल | delivery=डिलीवरी | tracking=ट्रैकिंग | order=ऑर्डर | product=प्रोडक्ट | info=इन्फ़ो
information=इन्फ़ॉर्मेशन | clear=क्लियर | permission=परमिशन | request=रिक्वेस्ट | website=वेबसाइट
websites=वेबसाइट्स | personal=पर्सनल | guess=गेस | instructions=इंस्ट्रक्शंस | smile=स्माइल
expected=एक्सपेक्टेड | arrival=अराइवल | shipping=शिपिंग | shipment=शिपमेंट | question=क्वेश्चन
answer=आंसर | important=इम्पॉर्टेंट | support=सपोर्ट | normal=नॉर्मल | process=प्रोसेस | option=ऑप्शन
options=ऑप्शंस | result=रिज़ल्ट | results=रिज़ल्ट्स | issue=इश्यू | error=एरर | reason=रीज़न
change=चेंज | save=सेव | delete=डिलीट | install=इंस्टॉल | user=यूज़र | voice=वॉइस | mic=माइक
speaker=स्पीकर | sound=साउंड | command=कमांड | location=लोकेशन | city=सिटी | country=कंट्री
india=इंडिया | rain=रेन | sunny=सनी | cloudy=क्लाउडी | hot=हॉट | cold=कोल्ड | minimum=मिनिमम
maximum=मैक्सिमम | total=टोटल | price=प्राइस | budget=बजट | health=हेल्थ | food=फ़ूड | diet=डाइट
exercise=एक्सरसाइज़ | study=स्टडी | work=वर्क | job=जॉब | interview=इंटरव्यू | homework=होमवर्क
friend=फ़्रेंड | family=फ़ैमिली | love=लव | care=केयर | sweet=स्वीट | cute=क्यूट | funny=फ़नी
joke=जोक | story=स्टोरी | series=सीरीज़ | episode=एपिसोड | channel=चैनल | playlist=प्लेलिस्ट
track=ट्रैक | artist=आर्टिस्ट | album=एल्बम | ph=पीएच | etc=वग़ैरह | percentage=परसेंटेज
aaungi aungi=आऊँगी | bataungi=बताऊँगी | bhejungi=भेजूँगी | bolti=बोलती | dilaungi=दिलाऊँगी | kholungi=खोलूँगी
rahungi=रहूँगी | sunungi=सुनूँगी | dekhungi=देखूँगी | sochungi=सोचूँगी | likhungi=लिखूँगी | padhungi=पढ़ूँगी
samjhaungi=समझाऊँगी | rakhungi=रखूँगी | milungi=मिलूँगी | chahungi=चाहूँगी | jaanti janti=जानती | sunti=सुनती
samajhti samjhti=समझती | dekhti=देखती | sochti=सोचती | likhti=लिखती | bhejti=भेजती | chuki=चुकी | payi paayi=पाई
thak=थक | thaka=थका | thaki=थकी | thake=थके | pyari=प्यारी | fikar fikr=फ़िक्र | mehnat=मेहनत | bhookh bhook bhukh=भूख
"""


def _load_table(table: str) -> dict:
    words: dict = {}
    for entry in table.replace("\n", "|").split("|"):
        if "=" not in entry:
            continue
        spellings, devanagari = entry.split("=", 1)
        for spelling in spellings.split():
            words.setdefault(spelling.strip().lower(), devanagari.strip())
    return words


WORDS = _load_table(_TABLE)

# ---- anything else, by sound ----------------------------------------------------
_CONSONANTS = [
    ("chh", "छ"), ("cch", "च्छ"), ("ksh", "क्ष"), ("shh", "श"),
    ("ch", "च"), ("kh", "ख"), ("gh", "घ"), ("jh", "झ"), ("th", "थ"), ("dh", "ध"), ("ph", "फ"),
    ("bh", "भ"), ("sh", "श"), ("ck", "क"),
    ("k", "क"), ("g", "ग"), ("c", "क"), ("j", "ज"), ("t", "ट"), ("d", "ड"), ("n", "न"), ("p", "प"),
    ("b", "ब"), ("m", "म"), ("y", "य"), ("r", "र"), ("l", "ल"), ("v", "व"), ("w", "व"), ("s", "स"),
    ("h", "ह"), ("f", "फ़"), ("z", "ज़"), ("q", "क़"), ("x", "क्स"),
]
# vowel -> (on its own, after a consonant)
_VOWELS = [
    ("aa", ("आ", "ा")), ("ai", ("ऐ", "ै")), ("au", ("औ", "ौ")), ("ee", ("ई", "ी")), ("ii", ("ई", "ी")),
    ("oo", ("ऊ", "ू")), ("uu", ("ऊ", "ू")), ("ou", ("औ", "ौ")), ("ei", ("ए", "े")),
    ("a", ("अ", "")), ("i", ("इ", "ि")), ("u", ("उ", "ु")), ("e", ("ए", "े")), ("o", ("ओ", "ो")),
]
_VIRAMA = "्"


def _match(table, word: str, i: int):
    for latin, out in table:
        if word.startswith(latin, i):
            return latin, out
    return None, None


# Letter groups only Hindi spells - a word with one is read with Hindi's
# dental t/d ("dukaan" -> दुकान); others are taken for English, whose t/d an
# Indian speaker says retroflex ("data" -> डाटा).
_HINDI_LOOK = re.compile(r"aa|bh|kh|gh|jh|dh|chh|ii|uu")


def by_sound(word: str) -> str:
    """A word not in the table, letter group by letter group: "kanpur" ->
    "कन्पुर". Word-final "a"/"i" are long, as Hinglish spells them ("kitna",
    "kabhi"); a consonant before another one is joined to it."""
    word = word.lower()
    dental = bool(_HINDI_LOOK.search(word))
    out = []
    after_consonant = False
    i = 0
    while i < len(word):
        latin, devanagari = _match(_CONSONANTS, word, i)
        if latin:
            if dental and latin in ("t", "d"):
                devanagari = "त" if latin == "t" else "द"
            if after_consonant:
                out.append(_VIRAMA)
            out.append(devanagari)
            after_consonant = True
            i += len(latin)
            continue
        latin, forms = _match(_VOWELS, word, i)
        if latin:
            at_end = i + len(latin) == len(word)
            alone, sign = forms
            if after_consonant:
                if latin == "a":
                    sign = "ा" if at_end and len(word) > 2 else ""
                elif latin == "i" and at_end:
                    sign = "ी"
                out.append(sign)
            else:
                out.append("ई" if latin == "i" and at_end and out else alone)
            after_consonant = False
            i += len(latin)
            continue
        out.append(word[i])
        after_consonant = False
        i += 1
    return "".join(out)


_LETTER_NAMES = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (
    "ए", "बी", "सी", "डी", "ई", "एफ़", "जी", "एच", "आई", "जे", "के", "एल", "एम", "एन", "ओ", "पी", "क्यू", "आर",
    "एस", "टी", "यू", "वी", "डब्ल्यू", "एक्स", "वाई", "ज़ेड")))


def word_to_devanagari(word: str) -> str:
    """The table's spelling; an all-capitals short word letter by letter
    ("AI" -> "एआई", "PDF" -> "पीडीएफ़"); else by sound."""
    known = WORDS.get(word.lower())
    if known:
        return known
    if word.isupper() and 2 <= len(word) <= 5:
        return "".join(_LETTER_NAMES[ch] for ch in word)
    return by_sound(word)


_LATIN_WORD = re.compile(r"[A-Za-z]+")
_GREETING = re.compile(r"^(\s*)(hi+|hey)\b(?=\s*[,!.])", re.IGNORECASE)
# "use" is उसे ("use bata do") - but English "use" before a form of karna ("app use karo").
_USE_KAR = re.compile(r"\buse(?=\s+(?:kar|karo|karna|karne|karte|karta|karti|kiya|kiye|karke|karein|karen|"
                      r"kariye|kijiye|karunga|karungi|karenge|karoge)\b)", re.IGNORECASE)


def to_devanagari(text: str) -> str:
    """`text` with every Latin-letter word in Devanagari; digits, punctuation
    and Devanagari stay as they are. A leading "Hi," is the greeting."""
    text = _GREETING.sub(lambda m: m.group(1) + ("हाय" if m.group(2).lower().startswith("hi") else "हे"), text or "")
    text = _USE_KAR.sub("यूज़", text)
    return _LATIN_WORD.sub(lambda m: word_to_devanagari(m.group(0)), text)
