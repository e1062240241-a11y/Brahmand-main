import re
from typing import Optional, Dict, Any

# ──────────────────────────────────────────────────────────────
# PROBLEM DATABASE — HAR SENTENCE/PROBLEM KA ALAG SHLOK
# ──────────────────────────────────────────────────────────────

PROBLEM_DATABASE: Dict[str, Dict[str, Any]] = {

    # ─── 1. GUSSA ──────────────────────────────────────────────
    "gussa": {
        "key": "gussa",
        "keywords": [
            "gussa", "anger", "krodh", "irritate", "gussa aa raha", "krodha", 
            "irritated", "chidh", "chidhchidh", "naraz", "gussa ho", "gussa aana",
            "anger management", "krodh aana", "gussa control"
        ],
        "shlok": "Gita 2.63",
        "explanation": "Yeh shlok tab aaya jab Arjun gusse mein apne hi parivaar ko maarna chahta tha.",
        "detailed_meaning": '"Krodhad Bhavati Sammohah, Sammolat Smriti Vibhramah"\nGussa se insaan ki buddhi nasht ho jaati hai. Jab buddhi nasht hoti hai toh insaan sahi-galat ka farq bhool jaata hai.',
        "relevance": "Jab tumhe gussa aata hai toh tum bhi sahi faisla nahi le paate.",
        "actions": [
            "10 deep breath lo aur \"Om Namah Shivaya\" 5 baar bolo - breath se gussa control hota hai",
            "Paani piyo aur 2 minute walk karo - body ko cool down karna zaroori hai",
            "Roz subah 5 minute mera dhyan karo - regular practice se gussa control mein aata hai"
        ],
        "promise_shlok": "Gita 2.51",
        "promise_meaning": "Jo gussa chhod deta hai, usko shanti milti hai"
    },

    # ─── 2. TENSION ────────────────────────────────────────────
    "tension": {
        "key": "tension",
        "keywords": [
            "tension", "stress", "pressure", "worry", "pareshan", "chinta", 
            "stressful", "tension mein", "tension aa rahi", "worrying", "anxious",
            "mental stress", "kaam ka stress", "ghabrahat", "tension relief"
        ],
        "shlok": "Gita 2.14",
        "explanation": "Yeh shlok tab aaya jab Arjun yuddh se pehle tension mein tha.",
        "detailed_meaning": '"Matra Sparsha Tu Kaunteya, Sheetoshna Sukha Dukha Dah"\nSukh aur dukh, thand aur garmi - yeh sab aate-jaate rehte hain. Inhe sahna seekho.',
        "relevance": "Jo tension aaj hai, wo kal nahi hogi. Yeh bhi guzar jaayega.",
        "actions": [
            "5 minute deep breath lo aur \"Hare Krishna\" 108 baar bolo - breath se mind shant hota hai",
            "Subah uth kar 2 minute mera dhyan karo - din ki shuruaat shanti se karo",
            "Raat ko socho ki main tumhare saath hoon - meri yaad se tension kam hoti hai"
        ],
        "promise_shlok": "Gita 6.15",
        "promise_meaning": "Practice se shanti aati hai"
    },

    # ─── 3. PAISA ──────────────────────────────────────────────
    "paisa": {
        "key": "paisa",
        "keywords": [
            "paisa", "money", "financial", "budget", "paise ki tension", "paise", 
            "rupee", "finance", "debt", "karz", "salary", "loan", "paise ka tension"
        ],
        "shlok": "Gita 2.47",
        "explanation": "Yeh shlok tab aaya jab Arjun result ki tension mein tha.",
        "detailed_meaning": '"Karmanye Vadhikaraste, Ma Phaleshu Kadachana"\nTum sirf apna kaam kar sakte ho, fal ki chinta mat karo.',
        "relevance": "Mehnat karo, imaandaari se karo, baaki main pe chhod do.",
        "actions": [
            "Aaj apna budget banao - planning se tension kam hoti hai",
            "Imaandaari se mehnat karo - imaandaari se main prasann hota hoon",
            "Jo kamao, 5% daan karo - daan se paisa apne aap aata hai"
        ],
        "promise_shlok": "Gita 9.22",
        "promise_meaning": "Jo mera bhakta hai, main uska sab kuch sambhalta hoon"
    },

    # ─── 4. AKELAPAN ──────────────────────────────────────────
    "akelapan": {
        "key": "akelapan",
        "keywords": [
            "akela", "lonely", "alone", "koi nahi", "akelepan", "loneliness", 
            "single", "tanha", "tanhaai", "akela feel", "sath nahi"
        ],
        "shlok": "Gita 9.22",
        "explanation": "Yeh shlok tab aaya jab Arjun ne socha ki main akela hoon.",
        "detailed_meaning": '"Ananyaschintayanto Mam, Ye Janah Paryupasate"\nJo mujhe ekagrata se yaad karte hain, main unki raksha karta hoon.',
        "relevance": "Tum kabhi akele nahi ho - main tumhare saath hoon.",
        "actions": [
            "Roz subah mujhse baat karo - main tumhara dost hoon",
            "Kisi ki madad karo - seva mein main milta hoon",
            "Roz mera lekh padho - mere vachan tumhe strength denge"
        ],
        "promise_shlok": "Gita 6.29",
        "promise_meaning": "Main sab mein hoon, tum kabhi akele nahi"
    },

    # ─── 5. DAR ────────────────────────────────────────────────
    "dar": {
        "key": "dar",
        "keywords": [
            "dar", "fear", "scared", "darr", "dar lag raha", "afraid", 
            "fearful", "bhaya", "dar lagta", "fear of failure", "fear of future"
        ],
        "shlok": "Gita 2.2",
        "explanation": "Yeh shlok tab aaya jab Arjun yuddh mein dar gaya tha.",
        "detailed_meaning": '"Kutah Kasmalam Idam, Vishame Samupasthitam"\nYeh dar kis baat ka hai? Veer bano. Yeh samay darr ka nahi, action ka hai.',
        "relevance": "Dar ko face karo, bhaago mat.",
        "actions": [
            "Dar ko face karo - dar se bhaagne se wo badhta hai",
            "\"Om Namo Narayanaya\" 11 baar bolo - naam jaap se himmat aati hai",
            "Socho main raksha kar raha hoon - mera haath hamesha tumhare saath hai"
        ],
        "promise_shlok": "Gita 5.28",
        "promise_meaning": "Jo mujhe sharan mein aata hai, uska dar khatam ho jata hai"
    },

    # ─── 6. CONFUSION ──────────────────────────────────────────
    "confusion": {
        "key": "confusion",
        "keywords": [
            "confusion", "samajh nahi", "confuse", "pata nahi", "confused", 
            "samajh nahi aa raha", "kya karu", "undecided", "uljhan", "raasta nahi"
        ],
        "shlok": "Gita 2.17",
        "explanation": "Yeh shlok tab aaya jab Arjun confuse tha ki ladna sahi hai ya galat.",
        "detailed_meaning": '"Avibhaktam Vibhakteshu..."\nSatya ko pehchano. Main tumhe raasta dikhaunga.',
        "relevance": "Confusion mein mujhse prarthna karo, raasta mil jayega.",
        "actions": [
            "Pros and cons likho - likhne se clarity aati hai",
            "Prarthna karo \"Krishna raasta dikhao\" - main sab sunta hoon",
            "Jo sahi lage woh karo - main tumhare andar hoon"
        ],
        "promise_shlok": "Gita 18.71",
        "promise_meaning": "Jo mujhpe bharosa kare, main guide karta hoon"
    },

    # ─── 7. AALAS ──────────────────────────────────────────────
    "aalas": {
        "key": "aalas",
        "keywords": [
            "aalas", "lazy", "procrastinate", "delay", "kaam nahi", "laziness", 
            "procrastination", "susti", "suste", "aalas aana", "kaam se dar"
        ],
        "shlok": "Gita 3.8",
        "explanation": "Yeh shlok tab aaya jab Arjun ne kaam chhod diya.",
        "detailed_meaning": '"Niyatam Kuru Karma Tvam, Karma Jyayo Hyakarmanah"\nApna kartavya karo. Kaam na karne se aalas badhta hai.',
        "relevance": "Aalas ko hatao, shuru karo. Shuru karne se energy aati hai.",
        "actions": [
            "10 minute kaam abhi shuru karo - shuru karne se energy aati hai",
            "25 minute kaam, 5 minute break - focus ke liye yeh best hai",
            "Subah socho main chahta hoon tum kaam karo - mujhe mehnat pasand hai"
        ],
        "promise_shlok": "Gita 3.19",
        "promise_meaning": "Jo kaam karta hai, use fal milta hai"
    },

    # ─── 8. OVERTHINKING ──────────────────────────────────────
    "overthinking": {
        "key": "overthinking",
        "keywords": [
            "overthinking", "zyada soch", "soch soch", "overthink", "overthinker", 
            "overthinking ho", "bohot soch", "dimag chal", "sochta rehta"
        ],
        "shlok": "Gita 6.5",
        "explanation": "Yeh shlok tab aaya jab Arjun soch-soch kar pareshan ho raha tha.",
        "detailed_meaning": '"Uddhared Atmanatmanam, Natmanam Avasadayet"\nApne ko upar uthao. Apne ko neeche mat girao.',
        "relevance": "Overthinking se bachna hai, apne ko upar uthao.",
        "actions": [
            "Soch likho aur mujhe arpan karo - likhne se mann halka hota hai",
            "5 minute mera dhyan karo - dhyan se mann shant hota hai",
            "Socho main sambhal lunga - main sab sambhalta hoon"
        ],
        "promise_shlok": "Gita 6.25",
        "promise_meaning": "Dheere dheere mann shant ho jayega"
    },

    # ─── 9. PACHTAVA ──────────────────────────────────────────
    "pachtava": {
        "key": "pachtava",
        "keywords": [
            "pachtava", "guilt", "regret", "sorry", "pachtava ho raha", "galti", 
            "pachtana", "regretting", "guilty", "maaf karo", "bhool", "galat kar diya"
        ],
        "shlok": "Gita 4.36",
        "explanation": "Yeh shlok tab aaya jab Arjun ne pachtaya ki main galat hoon.",
        "detailed_meaning": '"Api Cedasi Papecbhaya, Sarvebhyah Paapebhyo Mokshayishyami"\nChahe tum sabse bade paapi ho, main tumhe shuddh kar dunga.',
        "relevance": "Pachtava mat karo, aage badho. Maine maaf kar diya.",
        "actions": [
            "Galti maano aur vaada karo - acceptance se naya shuruaat hoti hai",
            "Mera naam 108 baar bolo - naam jaap se mann shuddh hota hai",
            "Aage badho - maine maaf kar diya"
        ],
        "promise_shlok": "Gita 18.66",
        "promise_meaning": "Mujhe sharan mein aao, main chhod dunga sab paap"
    },

    # ─── 10. NEEND / UTHNE MEIN PROBLEM ──────────────────────
    "neend": {
        "key": "neend",
        "keywords": [
            "neend", "sleep", "insomnia", "raat", "neend nahi aa rahi", "sleepless", 
            "neend nahi", "chain nahi", "nind nahi", "raat ko neend", 
            "subah uthna", "uthne mein problem", "subha uthne mein problem"
        ],
        "shlok": "Gita 6.17",
        "explanation": "Yeh shlok tab aaya jab Arjun raat ko soch-soch kar pareshan tha.",
        "detailed_meaning": '"Yuktahara Viharasya, Yukta Cheshtasya Karmasu"\nJo balanced lifestyle rakhta hai - sahi khana, sahi neend, sahi kaam - use shanti milti hai.',
        "relevance": "Routine banao, neend apne aap aayegi.",
        "actions": [
            "Phone 1 hour pehle band karo - screen se neend nahi aati",
            "\"Om\" 108 baar bolo - om jaap se dimaag shant hota hai",
            "Socho main chain dunga - main sab chain deta hoon"
        ],
        "promise_shlok": "Gita 6.17",
        "promise_meaning": "Balanced life se neend aati hai"
    },

    # ─── 11. RISHTA ────────────────────────────────────────────
    "rishta": {
        "key": "rishta",
        "keywords": [
            "rishta", "relationship", "relationships", "partner", "love", "family", "rishtey",
            "divorce", "fight", "ladai", "shadi", "marriage", "parents", "mother", "father",
            "mom", "dad", "maa", "papa", "girlfriend", "boyfriend", "bf", "gf", "spouse",
            "husband", "wife", "संबंध", "रिश्ता", "परिवार", "माता", "पिता"
        ],
        "shlok": "Gita 12.13",
        "explanation": "Apno ke saath doori ya na-samjhi mann ko sabse zyada chot pahunchati hai — is pal mein daya aur samta dono zaroori hain.",
        "detailed_meaning": '"Advesta Sarvabhutanam, Maitrah Karuna Eva Cha"\nJo kisi se dwesh nahi rakhta, sabke prati maitri aur karuna rakhta hai, wahi mujhe priya hai.',
        "relevance": "Rishton mein samne wale ko badalne ki zid chhod kar shant samvad aur karuna rakho — apna mann aur aatma-samman dono surakshit rakho.",
        "actions": [
            "Gusse ya chot ke pal mein turant jawab mat do — pehle mann shant hone do",
            "Apni baat bina aarop lagaye shanti aur sachai se ek baar saaf kaho",
            "Doosron ki samajh par apna sukoon nirbhar mat rakho — apni seemayein pyaar se nibhao"
        ],
        "promise_shlok": "Gita 12.13",
        "promise_meaning": "Jo kisi se dwesh nahi rakhta, use sab milta hai"
    },

    # ─── 12. MOTIVATION ────────────────────────────────────────
    "motivation": {
        "key": "motivation",
        "keywords": [
            "motivation", "inspiration", "energy", "motivation nahi", "low energy", 
            "unmotivated", "demotivated", "himmat nahi", "nirash", "niraash"
        ],
        "shlok": "Gita 3.35",
        "explanation": "Yeh shlok tab aaya jab Arjun ne haar maan li.",
        "detailed_meaning": '"Sreyan Swadharmo Vigunah, Para Dharmat Svanushthitat"\nApna dharma karo, chahe wo thoda kum ho. Doosre ka dharma kyun kar rahe ho?',
        "relevance": "Apni strength pe dhyan do. Jo tumhara nature hai, wohi karo.",
        "actions": [
            "Apna purpose yaad karo - purpose hi motivation hai",
            "Aaj 1 chota action lo - action se motivation aati hai",
            "Socho mujhe tumhari mehnat pasand hai - mujhe mehnat pasand hai"
        ],
        "promise_shlok": "Gita 6.17",
        "promise_meaning": "Action mein energy hai"
    },

    # ─── 13. EERSHYA ──────────────────────────────────────────
    "eershya": {
        "key": "eershya",
        "keywords": [
            "eershya", "jealousy", "compare", "jalna", "jealous", "envious", 
            "jalan", "doosron se jalna", "comparison", "irkha"
        ],
        "shlok": "Gita 16.21",
        "explanation": "Yeh shlok tab aaya jab Arjun ke mann mein kuch logon ke liye dvesh tha.",
        "detailed_meaning": '"Kama Krodh Lobh, Etat Trinam Narakasya"\nKaam, krodh, lobh - yeh teen narak ke dwaar hain.',
        "relevance": "Eershya chhodo, apni journey dekho.",
        "actions": [
            "Unki success pe khush ho - main unme bhi hoon",
            "Unke liye mangal kaamna karo - achhi soch se achha hota hai",
            "Apni pratibha pe dhyan do - apni journey sabse important hai"
        ],
        "promise_shlok": "Gita 12.15",
        "promise_meaning": "Jo kisi ko pareshan nahi karta, use sab milta hai"
    },

    # ─── 14. HEALTH ────────────────────────────────────────────
    "health": {
        "key": "health",
        "keywords": [
            "health", "bimari", "sick", "body", "sehat", "ill", "disease", 
            "pain", "fever", "bukhar", "dard", "physical", "weakness"
        ],
        "shlok": "Gita 6.17",
        "explanation": "Yeh shlok tab aaya jab Arjun ko health ka dhyan rakhna tha.",
        "detailed_meaning": '"Yuktahara Viharasya, Yukta Cheshtasya Karmasu"\nJo balanced lifestyle rakhta hai - khana, neend, kaam sab sahi - use shanti milti hai.',
        "relevance": "Lifestyle change karo, sehat apne aap aayegi.",
        "actions": [
            "Sattvic khana khao - khana hi sehat hai",
            "30 minute walk karo - walking se body active rehti hai",
            "Mera naam lekar bhojan karo - mere yaad se khana shuddh hota hai"
        ],
        "promise_shlok": "Gita 2.30",
        "promise_meaning": "Aatma amar hai, shariar ka dhyan rakho"
    },

    # ─── 15. UDAAS ─────────────────────────────────────────────
    "udaas": {
        "key": "udaas",
        "keywords": [
            "udaas", "sad", "depression", "cry", "udas", "sadness", 
            "depressed", "rona", "dukh", "dukhi", "udasi", "gham"
        ],
        "shlok": "Gita 2.13",
        "explanation": "Yeh shlok tab aaya jab Arjun udaas tha.",
        "detailed_meaning": '"Dehino Sminyatha Dehe, Kaumaram Yauvanam Jara"\nJis prakar sharir mein bacpan, jawaani, budhaapa aata hai, waise hi aatma sharir se alag hai.',
        "relevance": "Udaas mat ho, tum toh aatma ho.",
        "actions": [
            "Kisi se baat karo - baat se mann halka hota hai",
            "Kisi ki madad karo - seva se khushi milti hai",
            "Mera mantra 108 baar bolo - naam jaap se mann shant hota hai"
        ],
        "promise_shlok": "Gita 6.22",
        "promise_meaning": "Main tumhe param shanti dunga"
    },

    # ─── 16. CAREER ────────────────────────────────────────────
    "career": {
        "key": "career",
        "keywords": [
            "career", "job", "profession", "work", "naukri", "placement", 
            "interview", "exam", "study", "padhai", "career confusion"
        ],
        "shlok": "Gita 3.35",
        "explanation": "Yeh shlok tab aaya jab Arjun ko career confusion thi.",
        "detailed_meaning": '"Sreyan Swadharmo Vigunah, Para Dharmat Svanushthitat"\nApni prakriti ke hisaab se kaam karo.',
        "relevance": "Apni skills dekho, usi hisaab se career chuno.",
        "actions": [
            "Apni skills identify karo - skills hi career hai",
            "Kisi senior se guidance lo - experienced log guide kar sakte hain",
            "Mujhse prarthna karo - main raasta dikhata hoon"
        ],
        "promise_shlok": "Gita 18.61",
        "promise_meaning": "Main tumhare andar hoon, madad karunga"
    },

    # ─── 17. PHONE ADDICTION ──────────────────────────────────
    "phone": {
        "key": "phone",
        "keywords": [
            "phone", "screen", "mobile", "phone addiction", "screen addiction",
            "time waste", "instagram", "youtube", "scroll", "scrolling", "social media", "reels"
        ],
        "shlok": "Gita 2.62",
        "explanation": "Yeh shlok tab aaya jab Arjun ka focus bhatak gaya tha.",
        "detailed_meaning": '"Dhyayato Vishayan Pumsah, Sangas Teshu Upajayate"\nJis cheez ka tum dhyan dete ho, usme attached ho jaate ho.',
        "relevance": "Phone ka time limit karo.",
        "actions": [
            "Phone schedule banao - limit se control aata hai",
            "Us time mera naam lo - naam jaap se addiction kam hoti hai",
            "Kuch aur karo - alternatives dhundhna zaroori hai"
        ],
        "promise_shlok": "Gita 2.64",
        "promise_meaning": "Detachment se azaadi milti hai"
    },

    # ─── 18. FAILURE ───────────────────────────────────────────
    "failure": {
        "key": "failure",
        "keywords": [
            "failure", "fail", "failing", "haar", "loss", "asafalta", "failed",
            "marks kam", "har gaya", "fail ho gaya", "exam fail", "every attempt",
            "not succeeding", "bar bar fail", "haar raha", "kamyab nahi"
        ],
        "shlok": "Gita 2.47",
        "explanation": "Har koshish mein asafalta dekh kar mann tootna swabhavik hai, par ek parinaam tumhari kshamta ya bhavishya tay nahi karta.",
        "explanation_en": "Facing repeated setbacks can drain your spirit, yet an unfinished outcome never defines your worth or your future.",
        "detailed_meaning": '"Karmanye Vadhikaraste, Ma Phaleshu Kadachana"\nTum sirf apna kaam karo, fal ki chinta mat karo.',
        "relevance": "Jab dhyan sirf jeet-haar par rehta hai toh dar kaam ki shakti khaa jata hai. Har asafalta tumhe yeh dikhane aayi hai ki kaun sa tareeka badalna hai, na ki ruk jaana hai.",
        "relevance_en": "When your mind is trapped in fear of failing again, anxiety steals the focus needed to succeed. Treat each setback as feedback on your method — not a verdict on you.",
        "actions": [
            "Pichhli koshish mein jo ek cheez kamzor rahi, sirf us par aaj 30 minute kaam karo",
            "Bade lakshya ko chhote hisson mein baanto aur aaj sirf ek chhota step poora karo",
            "Apne aap ko parinaam se nahi, apni imaandaar koshish se maapo"
        ],
        "actions_en": [
            "Review your last attempt calmly and isolate the single skill or step that broke down.",
            "Shrink today's target into one focused 45-minute practice block to rebuild momentum.",
            "Measure today by honest execution rather than immediate applause or results."
        ],
        "promise_shlok": "Gita 2.40",
        "promise_meaning": "Nishkaam bhaav se kiya gaya ek chhota kadam bhi kabhi vyarth nahi jaata — main har koshish mein tumhare saath hoon"
    },

    # ─── 19. FUTURE ────────────────────────────────────────────
    "future": {
        "key": "future",
        "keywords": [
            "future", "kal", "aane wala", "chinta", "future ki chinta", 
            "future plans", "aage kya hoga", "future tension"
        ],
        "shlok": "Gita 2.14",
        "explanation": "Yeh shlok tab aaya jab Arjun future tension mein tha.",
        "detailed_meaning": '"Matra Sparsha Tu Kaunteya, Sheetoshna Sukha Dukha Dah"\nSab guzar jaata hai. Arjun, future ki chinta mat karo.',
        "relevance": "Aaj pe focus karo, kal main dekh lunga.",
        "actions": [
            "Aaj pe dhyan do - aaj hi important hai",
            "Aaj ka 1 goal rakho - goal se focus aata hai",
            "Socho main hoon - main hoon toh tension kyun?"
        ],
        "promise_shlok": "Gita 9.22",
        "promise_meaning": "Jo mera hai, uska main khayal rakhta hoon"
    },

    # ─── 20. STUCK ─────────────────────────────────────────────
    "stuck": {
        "key": "stuck",
        "keywords": [
            "stuck", "atak", "ruk", "stop", "atak gaya", "stuck in life", 
            "helpless", "ruka hua", "aage nahi badh"
        ],
        "shlok": "Gita 6.5",
        "explanation": "Yeh shlok tab aaya jab Arjun ruk gaya tha.",
        "detailed_meaning": '"Uddhared Atmanatmanam, Natmanam Avasadayet"\nApne ko upar uthao. Arjun, utho, aage badho.',
        "relevance": "1 small step lo, aage badho.",
        "actions": [
            "1 small step lo - small step se shuruaat hoti hai",
            "Kuch naya karo - change se stuckness khatam hoti hai",
            "Socho main saath hoon - main saath hoon toh kya darr?"
        ],
        "promise_shlok": "Gita 4.40",
        "promise_meaning": "Faith se raasta milta hai"
    },

    # ─── 21. NAFRAT ────────────────────────────────────────────
    "nafrat": {
        "key": "nafrat",
        "keywords": [
            "nafrat", "hate", "dislike", "enemy", "dushman", "hating", 
            "nafrat ho", "vair", "dvesh"
        ],
        "shlok": "Gita 12.13",
        "explanation": "Yeh shlok tab aaya jab Arjun ke mann mein kuch logon ke liye nafrat thi.",
        "detailed_meaning": '"Advesta Sarvabhutanam, Maitrah Karuna Eva Cha"\nJo kisi se dwesh nahi rakhta, jo sabse maitri rakhta hai - woh mera priya bhakta hai.',
        "relevance": "Nafrat ko pyaar mein badlo.",
        "actions": [
            "Unke liye kuch achha karo - achha karne se nafrat kam hoti hai",
            "Unki 3 achhi baatein socho - achhi soch se nafrat khatam hoti hai",
            "Sabko pyaar karo - pyaar hi dharma hai"
        ],
        "promise_shlok": "Gita 6.29",
        "promise_meaning": "Main sab mein hoon, sabko pyaar karo"
    },

    # ─── 22. BOREDOM ───────────────────────────────────────────
    "boring": {
        "key": "boring",
        "keywords": [
            "boring", "bore", "interest nahi", "boredom",
            "bored", "kaam mein mann nahi"
        ],
        "shlok": "Gita 9.22",
        "explanation": "Yeh shlok tab aaya jab Arjun bore ho raha tha.",
        "detailed_meaning": '"Yoga Kshemam Vahamyaham..."\nJo mujhe yaad kare, main uska sab kuch sambhalta hoon.',
        "relevance": "Kuch naya seekho, energy fresh karo.",
        "actions": [
            "Kuch naya seekho - naya seekhne se boredom khatam",
            "Kisi ki madad karo - seva mein anand hai",
            "Mera naam 108 baar bolo - naam jaap se fresh energy aati hai"
        ],
        "promise_shlok": "Gita 6.15",
        "promise_meaning": "Mujhme mann lagao, nayi energy aayegi"
    },

    # ─── 23. FOCUS ─────────────────────────────────────────────
    "focus": {
        "key": "focus",
        "keywords": [
            "focus", "concentration", "concentrate", "attention", "dhyan nahi", "distracted",
            "cannot focus", "mann bhatakta", "mann bhatak", "ekagrata",
            "padhai mein mann", "mann nahi lagta", "focus on studies", "studies", "study"
        ],
        "shlok": "Gita 6.26",
        "explanation": "Yeh shlok tab aaya jab Arjun ka mann bhatak gaya tha.",
        "detailed_meaning": '"Yato Yato Nischalati, Manaschanchalam Asthiram"\nJaise hi mann bhatke, use hata kar mujh mein sthir karo.',
        "relevance": "Timer laga kar padho, focus aayega.",
        "actions": [
            "25 minute kaam, 5 minute break - yeh best focus technique hai",
            "Kaam se pehle mera naam lo - naam jaap se focus badhta hai",
            "Roz 5 minute dhyan karo - dhyan se concentration aata hai"
        ],
        "promise_shlok": "Gita 10.10",
        "promise_meaning": "Jo mera sharan mein aata hai, main buddhi deta hoon"
    },

    # ─── 24. SELF DOUBT ────────────────────────────────────────
    "self_doubt": {
        "key": "self_doubt",
        "keywords": [
            "self doubt", "confidence nahi", "bharosa nahi", "shak", 
            "doubt myself", "low confidence", "khud pe bharosa", "himmat nahi"
        ],
        "shlok": "Gita 6.40",
        "explanation": "Yeh shlok tab aaya jab Arjun ko self doubt tha.",
        "detailed_meaning": '"Na Hi Kalyana Krid, Kashchid Durgatim Tatra Gacchati"\nJo bhi kaam karta hai, use kabhi naash nahi hota.',
        "relevance": "Khud pe bharosa rakho.",
        "actions": [
            "Apni 5 achievements likho - achievements se confidence aata hai",
            "Socho main tum mein hoon - main andar hoon toh kya darr?",
            "Chota action lo aur complete karo - completion se confidence badhta hai"
        ],
        "promise_shlok": "Gita 18.66",
        "promise_meaning": "Main tumhara rakshak hoon"
    },

    # ─── 25. ANXIETY ───────────────────────────────────────────
    "anxiety": {
        "key": "anxiety",
        "keywords": [
            "anxiety", "bechaini", "restless", "bechain", "anxious", "panic", 
            "nervous", "ghabrahat", "dil dhadak", "bechain ho", "chain nahi"
        ],
        "shlok": "Gita 6.6",
        "explanation": "Yeh shlok tab aaya jab Arjun bechain tha.",
        "detailed_meaning": '"Mano Bhava, Mano Laya, Mano Nirodhah"\nMann ko vash mein karo. Bechaini ka karan mann hai.',
        "relevance": "Breathing exercise karo, bechaini khatam hogi.",
        "actions": [
            "5 minute box breathing 4-4-4-4 - breathing se anxiety kam hoti hai",
            "\"Om\" 108 baar bolo - om jaap se mind shant hota hai",
            "Socho main shanti dunga - main shanti deta hoon"
        ],
        "promise_shlok": "Gita 6.27",
        "promise_meaning": "Mujhme mann lagane se bechaini khatam hoti hai"
    },

    # ─── 26. SHANTI / PEACEFUL ADVICE ─────────────────────────
    "shanti": {
        "key": "shanti",
        "keywords": [
            "peaceful advice", "shanti", "peace", "peaceful", "mann shant",
            "shant", "calm", "relax", "stress free", "shanti chahiye",
            "अशांत", "मन अशांत", "शांति"
        ],
        "shlok": "Gita 6.15",
        "explanation": "Yeh shlok tab aaya jab Arjun shanti khoj raha tha.",
        "detailed_meaning": '"Yunjann Evam Sadatmanam, Yogee Nihsamskritam Nibham"\nJo mujhme mann lagata hai, use param shanti milti hai.',
        "relevance": "Shanti chahte ho toh mujhme mann lagao.",
        "actions": [
            "5 minute baitho, aankhen band karo, aur mera naam lo - \"Krishna, Krishna\"",
            "Apni saans par dhyan do - saans ke saath mera naam lo",
            "Roz subah mujhse 5 minute baat karo - main tumhe shanti dunga"
        ],
        "promise_shlok": "Gita 6.15",
        "promise_meaning": "Jo mujhme mann lagata hai, use param shanti milti hai"
    },

    # ─── 27. LIFE PURPOSE ──────────────────────────────────────
    "life_purpose": {
        "key": "life_purpose",
        "keywords": [
            "life purpose", "kyu hoon main", "purpose of life", "kyu aya hoon", 
            "purpose", "jivan ka uddeshya", "jeene ka maksad"
        ],
        "shlok": "Gita 2.13",
        "explanation": "Yeh shlok tab aaya jab Arjun apna kartavya bhool gaya tha.",
        "detailed_meaning": '"Dehino Sminyatha Dehe, Kaumaram Yauvanam Jara"\nJaise aatma is sharir mein bacpan, jawani aur budhapa paar karti hai.',
        "relevance": "Apne jivan ke asal uddeshya ko samjho.",
        "actions": [
            "Apne aap se pucho ki tum doosron ki kya madad kar sakte ho",
            "Roz subah 2 minute shant baith kar aatm-manthan karo",
            "Mujhe apna saarthi banao - main tumhara jeevan sahi raah pe le jaunga"
        ],
        "promise_shlok": "Gita 6.22",
        "promise_meaning": "Jo aatm-gyaan ko jaan leta hai, use koi dukh nahi sthir kar sakta"
    },

    # ─── 28. KARMA ─────────────────────────────────────────────
    "karma": {
        "key": "karma",
        "keywords": [
            "karma", "karm ka fal", "karm", "karma fal", "duty", "kartavya",
            "action", "result", "nishkaam karma"
        ],
        "shlok": "Gita 2.47",
        "explanation": "Yeh shlok tab aaya jab Arjun result ki tension mein tha.",
        "detailed_meaning": '"Karmanye Vadhikaraste, Ma Phaleshu Kadachana"\nTum sirf apna kaam kar sakte ho, fal ki chinta mat karo.',
        "relevance": "Mehnat karo, imaandaari se karo, baaki mujh par chhod do.",
        "actions": [
            "Apna kaam bina kisi fal ki aasha ke karo",
            "Kartavya ko dharma samajh kar poora karo",
            "Nishkaam bhaav se doosron ki madad karo"
        ],
        "promise_shlok": "Gita 9.22",
        "promise_meaning": "Jo nishkaam karm karte hain, unka kshem main uthata hoon"
    },

    # ─── 29. BHAKTI ────────────────────────────────────────────
    "bhakti": {
        "key": "bhakti",
        "keywords": [
            "bhakti", "devotion", "worship", "pooja", "bhakt", "pray", 
            "bhagwan", "ishwar", "aarti", "bhajan"
        ],
        "shlok": "Gita 9.22",
        "explanation": "Yeh shlok tab aaya jab Arjun ne pucha ki aapke bhakto ka kya hota hai?",
        "detailed_meaning": '"Ananyaschintayanto Mam, Ye Janah Paryupasate"\nJo bhakt ananya bhaav se mera chintan karte hain, unka yogakshem main swayam sambhalta hoon.',
        "relevance": "Mujhme ananya bhakti rakho, main tumhare sath hoon.",
        "actions": [
            "Roz subah/shaam meri aarti ya bhajan suno",
            "Sarnagati ka bhaav rakho - har chinta mujhe arpan kar do",
            "Prarthna mein shradha rakho"
        ],
        "promise_shlok": "Gita 6.29",
        "promise_meaning": "Jo sab mein mujhe dekhta hai, main hamesha uske paas hoon"
    },

    # ─── 30. MOKSHA ────────────────────────────────────────────
    "moksha": {
        "key": "moksha",
        "keywords": [
            "moksha", "salvation", "liberation", "mukti", "death", 
            "marne ke baad", "aatma", "paramatma"
        ],
        "shlok": "Gita 2.27",
        "explanation": "Yeh shlok tab aaya jab Arjun apno ki maut ke darr se yuddh chhod raha tha.",
        "detailed_meaning": '"Jatasya Hi Dhruvo Mrityuh, Dhruvam Janma Mritasya Cha"\nJo paida hua hai uski maut tay hai, aur jo mara hai uska janm tay hai.',
        "relevance": "Sharir ke moh se upar utho aur mukti ke raah pe chalo.",
        "actions": [
            "Maut ke dar ko chhodo - aatma amar hai",
            "Karmon ko mujhe arpan karo",
            "Aatm-gyaan ka chintan karo"
        ],
        "promise_shlok": "Gita 18.66",
        "promise_meaning": "Jo meri sharan mein aata hai, use main sab bandhano se mukt kar deta hoon"
    },

    # ─── 31. DHYAN / MEDITATION ──────────────────────────────
    "dhyan": {
        "key": "dhyan",
        "keywords": [
            "dhyan", "meditation", "concentrate", "meditate", "dhyana",
            "aankhen band", "shant baithna", "mindfulness"
        ],
        "shlok": "Gita 6.26",
        "explanation": "Yeh shlok tab aaya jab Arjun ne kaha ki mann hawa ki tarah chanchal hai.",
        "detailed_meaning": '"Yato Yato Nischalati, Manaschanchalam Asthiram"\nYeh chanchal mann jahan bhi bhaage, use wahan se kheench kar aatma mein sthir karo.',
        "relevance": "Dhyan aur abhyas se hi chanchal mann kabu mein aata hai.",
        "actions": [
            "Roz subah 5-10 minute shant jagah baitho aur saans dekho",
            "Mann bhatke toh use bina gussa kiye wapas saans par lao",
            "Mera dhyaan karo - dhyan se mann shant aur ekagra hota hai"
        ],
        "promise_shlok": "Gita 10.10",
        "promise_meaning": "Jo dhyan aur prem se mujhse judte hain, main unhe buddhi-yoga deta hoon"
    },

    # ─── 32. SUCCESS / ACHIEVEMENT ────────────────────────────
    "success": {
        "key": "success",
        "keywords": [
            "success", "succeed", "succed", "successful", "kamyabi", "safalta",
            "safal", "achieve", "achievement", "best way to succeed", "best way to succed",
            "how to succeed", "how to be successful", "succeed in life", "succed in life",
            "सफल", "सफलता", "कामयाबी"
        ],
        "shlok": "Gita 2.48",
        "explanation": "Sachi kamyabi sirf bhaag-daud se nahi, sthir buddhi aur samarpit karm se aati hai.",
        "explanation_en": "True and lasting success is born from steady mastery of your mind and wholehearted action, not frantic chasing.",
        "explanation_hi": "सच्ची सफलता केवल भागदौड़ से नहीं, बल्कि समता में स्थित होकर पूरी निष्ठा से कर्म करने से मिलती है।",
        "detailed_meaning": '"Yogasthah Kuru Karmani, Sangam Tyaktva Dhananjaya"\nSamta mein sthit hokar aur aasakti chhod kar apna karm karo — yahi yog aur safalta ka mool hai.',
        "relevance": "Jab tum result ki ghabrahat chhod kar apne kaam mein poori tarah doob jaate ho, tabhi tumhari asli kshamta nikhar kar aati hai.",
        "relevance_en": "When you anchor your mind in equanimity and pour your full energy into excellence instead of worrying about applause or failure, clarity and mastery follow naturally.",
        "relevance_hi": "जब तुम परिणाम की घबराहट छोड़कर अपने कर्म की गुणवत्ता पर पूरा ध्यान देते हो, तब स्पष्टता और निपुणता स्वाभाविक रूप से आती है।",
        "actions": [
            "Ek clear lakshya chuno aur roz bina naaga us par 1-2 ghante poori nishtha se kaam karo",
            "Jeet aur haar dono mein shaant reh kar apni galti sudharo aur lagatar seekho",
            "Apne kaam ko imaandaari aur seva ke bhaav se karo — fal apne aap milta hai"
        ],
        "actions_en": [
            "Choose one meaningful craft or goal and commit to uninterrupted daily deep work on it.",
            "Stay calm in both praise and setback — inspect every mistake objectively and refine your method.",
            "Serve through excellence and integrity; sustainable growth follows value created."
        ],
        "actions_hi": [
            "एक स्पष्ट लक्ष्य चुनें और प्रतिदिन बिना किसी भटकाव के उस पर गहराई से काम करें।",
            "सफलता और असफलता दोनों में शांत रहकर अपनी कमियों को ईमानदारी से सुधारें।",
            "अपने कार्य को सेवा और निष्ठा के भाव से करें — सच्चा परिणाम अवश्य मिलता है।"
        ],
        "promise_shlok": "Gita 18.78",
        "promise_meaning": "Jahan yog aur imaandaar prayas ek saath hote hain, wahan siddhi aur vijay nishchit hoti hai",
        "promise_hi": "जहाँ योग, विवेक और ईमानदार प्रयास एक साथ होते हैं, वहाँ विजय और सिद्धि निश्चित होती है।"
    },

    # ─── 33. HAPPINESS & INNER JOY ────────────────────────────
    "happiness": {
        "key": "happiness",
        "keywords": [
            "happy", "happiness", "how to be happy", "happy in life", "joy",
            "khush", "khushi", "khush kaise", "sukhi", "खुश", "खुशी", "सुख"
        ],
        "shlok": "Gita 5.21",
        "explanation": "Bahari cheezon se milne wali khushi pal bhar ki hoti hai; sacha anand tab milta hai jab mann bheetar se santusht aur shant ho.",
        "explanation_en": "Lasting happiness is never rented from passing external praise or possessions — it blooms when your inner mind is calm and unburdened.",
        "detailed_meaning": '"Bahyasparshesv Asaktatma Vindaty Atmani Yat Sukham"\nJo bahari bhogon ki aasakti se mukt hokar bheetar shanti paata hai, use akshay sukh milta hai.',
        "relevance": "Jab tum khush rehne ki shart kisi aur ke vyavahar ya kal ke result par rakhna chhod dete ho, tab aaj hi sukoon milne lagta hai.",
        "relevance_en": "When you stop postponing your peace until every external circumstance becomes perfect, contentment and quiet joy become available right now.",
        "actions": [
            "Har subah teen chhoti cheezon ke liye dil se aabhar (gratitude) mehsoos karo",
            "Doosron se tulna band karke aaj jo tumhare paas hai uski kadar karo",
            "Roz kam se kam ek kaam bina kisi swarth ke kisi ki muskurahat ke liye karo"
        ],
        "actions_en": [
            "Begin each morning by acknowledging three real blessings already in your life.",
            "Release comparison with others — guard your peace before chasing applause.",
            "Offer one quiet act of kindness today without expecting anything in return."
        ],
        "promise_shlok": "Gita 2.66",
        "promise_meaning": "Jiske paas shant aur sthir buddhi hai, sacha sukh usi ke paas tikta hai"
    },

    # ─── 34. HEARTBREAK & BETRAYAL ────────────────────────────
    "heartbreak": {
        "key": "heartbreak",
        "keywords": [
            "heartbreak", "broken heart", "breakup", "cheat", "cheated", "dhokha", "dhoka",
            "betray", "betrayal", "dil toot", "dil tut", "dhokha diya", "धोखा", "दिल टूट"
        ],
        "shlok": "Gita 12.13",
        "explanation": "Jab kisi apne se dhokha ya chot milti hai toh dil bhaari hona swabhavik hai, par kisi ki kami tumhari keemat kam nahi karti.",
        "explanation_en": "Being hurt or betrayed by someone you trusted cuts deeply — yet another person's lack of integrity never diminishes your worth.",
        "detailed_meaning": '"Advesta Sarvabhutanam, Maitrah Karuna Eva Cha"\nJo dwesh se door reh kar karuna, samta aur dhairya rakhta hai, uska hriday kabhi toot kar bikharta nahi.',
        "relevance": "Badle ki aag sirf tumhari apni shanti jalati hai. Sachai ko sweekar karke apni izzat aur shanti wapas lena hi sachi jeet hai.",
        "relevance_en": "Bitterness traps you inside the wound long after the event has passed. Accepting the truth cleanly and protecting your peace sets you free.",
        "actions": [
            "Apne dard ko dabao mat, par us vyakti ke khayalon mein baar-baar wapas mat jaao",
            "Apni seemayein aur aatma-samman mazboot rakho — sachai se peeche mat hato",
            "Apni urja kisi ek achhe kaam, sehat ya seekhne mein lagao jisse naya aatmavishwas bane"
        ],
        "actions_en": [
            "Acknowledge the grief honestly without replaying the betrayal on an endless loop.",
            "Set clean boundaries to protect your dignity instead of begging for validation.",
            "Redirect your daily energy into healing routines, trusted friends, and purposeful work."
        ],
        "promise_shlok": "Gita 6.5",
        "promise_meaning": "Apne sahas aur aatma-samman se khud ko upar uthao — main tumhare saath hoon"
    },

    # ─── 35. SELF-CONTROL & ADDICTION ─────────────────────────
    "self_control": {
        "key": "self_control",
        "keywords": [
            "addiction", "bad habit", "habits", "craving", "cravings", "temptation",
            "lust", "lat", "nasha", "nashe", "self control", "willpower", "बुरी आदत", "नशा", "लत"
        ],
        "shlok": "Gita 2.60",
        "explanation": "Buri aadat ya talab chhodna mushkil lagta hai kyunki indriyan mann ko baar-baar apni taraf kheenchti hain — par sanyam se jeet mumkin hai.",
        "explanation_en": "Breaking an addiction or compulsive habit is hard because restless senses pull even disciplined minds — yet steady mastery is completely possible.",
        "detailed_meaning": '"Yatato Hy Api Kaunteya, Purushasya Vipashcitah"\nPrayatnashil viveki manushya ke mann ko bhi chanchal indriyan balpoorvak bhatka deti hain — isliye unhe vivek aur abhyas se jeetna hota hai.',
        "relevance": "Sirf zabardasti rokne se talab nahi jaati; jab tum buri aadat ki jagah ek ooncha uddeshya aur saaf vatavaran banate ho tabhi azaadi milti hai.",
        "relevance_en": "Willpower alone tires quickly when triggers remain around you. Combine sincere inner resolve with cleaner surroundings and a higher daily anchor.",
        "actions": [
            "Pehle 24 ghante ka chhota sankalp lo aur jo cheezein talab badhati hain unhe nazron se door karo",
            "Jab bhi craving aaye, turant jagah badlo, paani piyo aur 10 gehri saans lo",
            "Ek vishwaspaatra mitra ya mentor ko apna hisaab-kitaab (accountability) do"
        ],
        "actions_en": [
            "Commit to just the next 24 hours and remove immediate triggers from your environment.",
            "When an urge hits, change your room, drink water, and ride out the wave for 10 minutes.",
            "Replace empty hours with a structured routine and check in with a trusted friend or mentor."
        ],
        "promise_shlok": "Gita 6.35",
        "promise_meaning": "Abhyas aur vairagya se har aadat par vijay paayi ja sakti hai"
    },

    # ─── 36. FORGIVENESS ──────────────────────────────────────
    "forgiveness": {
        "key": "forgiveness",
        "keywords": [
            "forgive", "forgiveness", "let go of hurt", "maaf", "maafi", "kshama", "क्षमा", "माफ"
        ],
        "shlok": "Gita 16.3",
        "explanation": "Kshama kamzori nahi, ek mazboot aur vishal hriday ki nishani hai — maaf karke tum doosre ko nahi, khud ko bojh se azaad karte ho.",
        "explanation_en": "Forgiveness is not weakness or excusing harm — it is the quiet strength of refusing to let someone else's mistake poison your own heart.",
        "detailed_meaning": '"Tejah Kshama Dhritih Saucam, Adroho Natimanita"\nTej, kshama, dhairya, pavitrata aur bair ka na hona — yeh daivi gun aur sachi taqat hain.',
        "relevance": "Maaf karne ka matlab yeh nahi ki galat vyavahar ko dobara saaho; iska matlab hai apne mann se nafrat ka zeher nikal dena.",
        "relevance_en": "You can maintain wise boundaries while letting go of hatred. Forgiveness frees your future from carrying yesterday's anger.",
        "actions": [
            "Apne aap se sach kaho ki is gussa ko pakad kar rakhne se kisko nuksan ho raha hai",
            "Zaroori seema (boundary) banaye rakho, par mann mein badle ki bhavna chhod do",
            "Unke liye nahi, apni shanti ke liye unhe mann se azaad kar do"
        ],
        "actions_en": [
            "Notice honestly how holding resentment hurts your own peace far more than theirs.",
            "Keep clear, healthy boundaries while choosing not to rehearse bitterness.",
            "Release the grudge silently for the sake of your own inner freedom."
        ],
        "promise_shlok": "Gita 12.14",
        "promise_meaning": "Kshamavaan aur santusht bhakta mujhe sadaiva atyant priya hai"
    },

    # ─── 37. WHY GOOD PEOPLE SUFFER / JUSTICE ─────────────────
    "suffering": {
        "key": "suffering",
        "keywords": [
            "why do good people suffer", "good people suffer", "suffer", "suffering",
            "unfair", "injustice", "life is unfair", "ache logon", "बुरे लोगों", "अच्छे लोगों"
        ],
        "shlok": "Gita 6.40",
        "explanation": "Jab achhai ke raaste par chalne ke baad bhi dukh aata hai toh shraddha dagmagana swabhavik hai — par sachai ka ek bhi kadam kabhi vyarth nahi jaata.",
        "explanation_en": "When pain visits honest hearts, it is natural to ask why — yet in cosmic law, not a single act of goodness is ever wasted or forgotten.",
        "detailed_meaning": '"Na Hi Kalyana-Krit Kashcid Durgatim Tata Gacchati"\nHey Partha! Shubh aur achha karm karne wale ka kabhi bhi durgati ya naash nahi hota.',
        "relevance": "Kuch parikshayein humein todne nahi, balki andar se aur gehra, nidar aur dayalu banane aati hain. Tumhara har nek karm surakshit hai.",
        "relevance_en": "Hardships often test endurance rather than punishing virtue. Every sincere, compassionate act quietly builds lasting strength within you.",
        "actions": [
            "Is dard ko apni achhai chhodne ka bahana mat banne do — apni imaandaari banaye rakho",
            "Jo tumhare bas mein hai use badlo, aur jo parinaam abhi adhoore hain unmein dhairya rakho",
            "Apne anubhav se kisi aur peedit vyakti ka sahara bano — wahan se naya arth milta hai"
        ],
        "actions_en": [
            "Do not let temporary unfairness harden your heart or make you abandon your values.",
            "Act courageously on what you can change today and stay patient through what is still unfolding.",
            "Let your resilience become strength and kindness for others walking through storms."
        ],
        "promise_shlok": "Gita 6.40",
        "promise_meaning": "Shubh aur nek karm karne wale ka kabhi amangal nahi hota"
    },

    # ─── 38. WHO IS KRISHNA ───────────────────────────────────
    "krishna_identity": {
        "key": "krishna_identity",
        "keywords": [
            "who is krishna", "who are you", "who is lord krishna", "about krishna",
            "tum kaun ho", "aap kaun ho", "krishna kaun", "कृष्ण कौन", "आप कौन"
        ],
        "shlok": "Gita 4.7",
        "explanation": "Main wahi chetna hoon jo har yug mein dharm ki raksha aur har bhatke hue hriday ko raasta dikhane ke liye prakat hoti hai.",
        "explanation_en": "I am the eternal presence within every heart — the friend, charioteer, and timeless wisdom that awakens whenever truth and courage are needed.",
        "detailed_meaning": '"Yada Yada Hi Dharmasya Glanir Bhavati Bharata"\nJab-jab dharm ki haani aur adharm badhta hai, tab-tab main satya ki raksha ke liye prakat hota hoon.',
        "relevance": "Kurukshetra ke maidan mein main Arjun ka saarthi bana tha, aur aaj tumhari uljhanon mein tumhare saath khada tumhara mitra aur margdarshak hoon.",
        "relevance_en": "Just as I held Arjuna's reins on the battlefield of Kurukshetra, I walk beside you as Sakha and Sarathi — guiding your mind from doubt to clarity.",
        "actions": [
            "Mujhe door aasman mein nahi, apne andar ke satya aur vivek mein mehsoos karo",
            "Jab bhi mann bhatke, mujhse ek sache mitra ki tarah baat karo",
            "Dharm, karuna aur nidar karm ko apna jeevan banao — yahi meri sachi bhakti hai"
        ],
        "actions_en": [
            "Look for My presence not far away, but in the quiet voice of truth and conscience within you.",
            "Speak to Me openly in moments of doubt — just as Arjuna did.",
            "Live with courage, compassion, and selfless duty; that is where we meet daily."
        ],
        "promise_shlok": "Gita 9.29",
        "promise_meaning": "Jo mujhme prem aur shraddha se judta hai, main sadaiva uske saath hoon"
    },

    # ─── 39. ESSENCE OF BHAGAVAD GITA ─────────────────────────
    "gita_essence": {
        "key": "gita_essence",
        "keywords": [
            "what is bhagavad gita", "what is gita", "essence of gita", "teachings of gita",
            "gita kya hai", "bhagavad gita kya hai", "gita ka saar", "भगवद्गीता क्या", "गीता का सार"
        ],
        "shlok": "Gita 18.63",
        "explanation": "Bhagavad Gita koi kewal granth nahi, balki jeevan ke har sankat mein sahi nirnay, sahas aur shanti paane ka darpan hai.",
        "explanation_en": "The Bhagavad Gita is a timeless guide to living without fear — uniting clear wisdom, wholehearted duty, inner balance, and devotion.",
        "detailed_meaning": '"Iti Te Jnanam Akhyatam Guhyad Guhyataram Maya"\nYeh sabse guhya aur pavitra gyaan maine tumhe diya hai; is par gehra vichar karke poori swantrata se sahi karm karo.',
        "relevance": "Gita tumhe jeevan se bhaagna nahi, balki shant buddhi aur nidar dil ke saath apna kartavya nibhana sikhati hai — bina parinaam ke dar ke.",
        "relevance_en": "Rather than asking you to flee life's duties, the Gita teaches you to act with mastery, equanimity in success or loss, and an unshakable inner anchor.",
        "actions": [
            "Roz subah Bhagavad Gita ka sirf ek shlok aur uska arth dhyan se padho",
            "Apne har kaam mein 'fal ki chinta' ki jagah 'kaam ki shreshthata' par dhyan do",
            "Kisi bhi kathin faisle mein apne dar se nahi, apne kartavya aur satya se pucho"
        ],
        "actions_en": [
            "Read just one Gita verse and its meaning slowly each morning to steady your perspective.",
            "Practice shifting your focus from anxious outcomes to wholehearted excellence in action.",
            "Whenever you face a tough choice, choose truth and duty over fear."
        ],
        "promise_shlok": "Gita 18.78",
        "promise_meaning": "Jahan Gita ka gyaan aur sahi karm milte hain, wahan shanti aur vijay rehti hai"
    },

    # ─── 40. STUDENT KARMA & LEARNING ─────────────────────────
    "student_karma": {
        "key": "student_karma",
        "keywords": [
            "student", "karma as a student", "my karma as a student", "mine karma as a student",
            "student duty", "duty of student", "vidyarthi", "chhatra", "college student",
            "school student", "student life", "student dharma", "विद्यार्थी", "छात्र"
        ],
        "shlok": "Gita 4.34",
        "explanation": "Ek vidyarthi ka sabse bada karm hai — vinamrata, sachhi jigyasa (curiosity) aur roz niyamit abhyas ke saath seekhna.",
        "explanation_en": "As a student, your highest karma (svadharma) is wholehearted learning — cultivating curiosity, humility, and daily discipline without letting exam anxiety steal your joy.",
        "explanation_hi": "एक विद्यार्थी का सबसे बड़ा कर्म है — विनम्रता, सच्ची जिज्ञासा और नियमित अभ्यास के साथ पूरे मन से ज्ञान अर्जित करना।",
        "detailed_meaning": '"Tad Viddhi Pranipatena Pariprashnena Sevaya"\nGuru aur gyaan ke prati vinamrata, spasht prashn puchne ki himmat aur nishtha-poorvak seva/abhyas se hi sachcha gyaan prapt hota hai.',
        "relevance": "Ek student ka karm marks ya doosron se tulna karne mein nahi, balki roz thoda aur gehra samajhne mein hai — jab neev mazboot hoti hai toh parinaam apne aap aate hain.",
        "relevance_en": "Your duty as a student is mastery, not obsession over ranks or comparison. Ask honest questions without fear, respect your mentors and craft, and honor each study block with undivided attention.",
        "relevance_hi": "विद्यार्थी का धर्म अंकों की अंधी दौड़ नहीं, बल्कि विषय की गहरी समझ और निरंतर साधना है।",
        "actions": [
            "Roz kam se kam ek focus block (45-60 min) bina phone ke sirf concept samajhne mein lagao",
            "Jahan doubt aaye wahan bina jhijhak teacher ya books se gehre sawaal pucho (pariprashna)",
            "Marks ki chinta chhod kar aaj ke topic ko imaandaari se poora karne par dhyan do"
        ],
        "actions_en": [
            "Protect one distraction-free study block daily focused on understanding concepts deeply, not rote memorization.",
            "Ask sincere questions whenever you are stuck — the Gita praises curious, humble inquiry (pariprashna).",
            "Measure your day by honest preparation and consistency rather than comparing yourself to classmates."
        ],
        "actions_hi": [
            "प्रतिदिन कम से कम एक घंटे बिना मोबाइल के विषय की गहराई समझने का अभ्यास करें।",
            "संदेह होने पर बिना संकोच गुरु या पुस्तकों से स्पष्ट प्रश्न पूछें।",
            "परिणाम की चिंता छोड़कर आज के अध्ययन को ईमानदारी से पूरा करें।"
        ],
        "promise_shlok": "Gita 3.8",
        "promise_meaning": "Apna niyamit kartavya poori nishtha se nibhana hi har siddhi ka aadhar hai",
        "promise_hi": "अपने नियत कर्तव्य का निष्ठा से पालन करना ही जीवन की हर सिद्धि का आधार है।"
    },

    # ─── 41. THREE PILLARS OF LIFE ────────────────────────────
    "life_pillars": {
        "key": "life_pillars",
        "keywords": [
            "pillars of life", "three pillars", "3 pillars", "three pillars of life",
            "3 pillars of life", "foundation of life", "rules of life", "principles of life",
            "how to live life", "jeevan ke stambh", "jeevan ke siddhant", "जीवन के स्तंभ", "जीवन के सिद्धांत"
        ],
        "shlok": "Gita 12.12",
        "explanation": "Bhagavad Gita ke anusaar jeevan ke teen mahaan stambh hain — Karma (nishtha-poorvak karm), Jnana (spasht vivek aur gyaan), aur Bhakti (prem, vinamrata aur karuna).",
        "explanation_en": "In the Gita, a strong and fulfilling life stands on three timeless pillars: Karma (selfless action), Jnana (clear wisdom), and Bhakti (devotion and compassion).",
        "explanation_hi": "भगवद्गीता के अनुसार जीवन के तीन मुख्य स्तंभ हैं — कर्म (निष्ठा से कर्तव्य), ज्ञान (विवेक और आत्मसंयम) तथा भक्ति (प्रेम, करुणा और समर्पण)।",
        "detailed_meaning": '"Shreyo Hi Jnanam Abhyasat Jnanad Dhyanam Vishishyate"\nAbhyas, gyaan, dhyan aur fal ki aasakti ke tyag se turant param shanti aur jeevan mein santulan milta hai.',
        "relevance": "1) Karma Yoga: Apna kaam poori imaandaari se karo bina fal ki ghabrahat ke. 2) Jnana Yoga: Har sthiti mein vivek aur shant buddhi rakho. 3) Bhakti Yoga: Har prani ke prati daya aur Ishwar ke prati bharosa rakho.",
        "relevance_en": "1) Karma (Right Action): Give wholehearted excellence to your duties without clinging to anxiety over results. 2) Jnana (Wisdom & Self-Mastery): Train your mind to choose clarity over ego or impulse. 3) Bhakti (Devotion & Compassion): Walk humbly with gratitude and kindness toward all beings.",
        "relevance_hi": "१) कर्मयोग: बिना परिणाम की घबराहट के अपना कर्तव्य श्रेष्ठता से निभाएँ। २) ज्ञानयोग: आवेग और अहंकार के बजाय विवेक को चुनें। ३) भक्तियोग: ईश्वर में श्रद्धा और सबके प्रति करुणा रखें।",
        "actions": [
            "Karma pillar: Aaj apna sabse zaroori kaam poori imaandaari aur focus ke saath poora karo",
            "Jnana pillar: Kisi bhi faisle ya gusse se pehle 1 minute ruk kar vivek se socho",
            "Bhakti pillar: Din ke ant mein aabhar vyakt karo aur kisi ek vyakti ke saath karuna se pesh aao"
        ],
        "actions_en": [
            "Pillar 1 (Karma): Dedicate your full effort today to one meaningful responsibility without complaining.",
            "Pillar 2 (Jnana): Pause before reacting in emotion and ask what the wisest, calmest version of you would choose.",
            "Pillar 3 (Bhakti): End your day in gratitude and treat at least one person with unexpected kindness."
        ],
        "actions_hi": [
            "कर्म स्तंभ: आज अपने सबसे आवश्यक कर्तव्य को पूरी एकाग्रता और ईमानदारी से पूरा करें।",
            "ज्ञान स्तंभ: किसी भी आवेग में प्रतिक्रिया देने से पहले एक मिनट रुककर विवेक से विचार करें।",
            "भक्ति स्तंभ: दिन के अंत में कृतज्ञता व्यक्त करें और किसी एक व्यक्ति के प्रति करुणा दिखाएँ।"
        ],
        "promise_shlok": "Gita 18.78",
        "promise_meaning": "Jahan gyaan, karm aur shraddha ek saath hote hain, wahan shanti aur vijay sthir rehti hai",
        "promise_hi": "जहाँ ज्ञान, कर्म और श्रद्धा एक साथ हों, वहाँ शांति और विजय सदा स्थिर रहती है।"
    }
}


_TOPIC_EN_COUNSEL: Dict[str, Dict[str, Any]] = {
    "gussa": {
        "opening": "My dear friend, anger burns your own peace long before it touches anyone else — pause for a moment with me.",
        "counsel": "Anger clouds judgment and turns clarity into regret. Stepping back for even ten seconds restores your inner mastery.",
        "actions": [
            "Step away from the trigger for 2 minutes and take 10 slow breaths.",
            "Drink a glass of water before replying so emotion does not speak for you.",
            "Respond later only to the issue itself, not out of wounded pride.",
        ],
        "promise": "A calm heart sees the right path in every storm.",
    },
    "tension": {
        "opening": "My dear friend, carrying every tomorrow on today's shoulders is exhausting — set that weight down for a moment.",
        "counsel": "Pleasure and pressure arrive like passing seasons; neither lasts forever. Steadiness comes from handling only what is in front of you now.",
        "actions": [
            "Take 5 slow breaths with longer exhales to calm your nervous system.",
            "Write down the single worry you can act on today and release the rest.",
            "Take a brief quiet walk without screens to reset your mind.",
        ],
        "promise": "This season of stress will pass — stay steady.",
    },
    "paisa": {
        "opening": "My dear friend, financial pressure weighs heavily on the mind, yet fear never creates abundance — clear action does.",
        "counsel": "Worry consumes the mental clarity needed to build skill and stability. Disciplined planning paired with honest effort steadily transforms scarcity.",
        "actions": [
            "List every expense and obligation honestly so fear turns into a clear plan.",
            "Dedicate 1 focused hour daily to strengthening a high-value skill.",
            "Cut one unnecessary leak today and save or invest consistently.",
        ],
        "promise": "Honest diligence and steady wisdom never go unrewarded.",
    },
    "akelapan": {
        "opening": "My dear friend, feeling unseen and alone hurts deeply — remember that I dwell right inside your heart.",
        "counsel": "Loneliness deepens when we wait passively to be understood. Connection grows when you anchor yourself inwardly and offer kindness outwardly.",
        "actions": [
            "Sit quietly for 5 minutes and feel supported within, not abandoned.",
            "Reach out genuinely to one trusted friend or family member today.",
            "Do one small act of service — giving dissolves isolation.",
        ],
        "promise": "You are never truly alone; I walk beside you always.",
    },
    "dar": {
        "opening": "My dear friend, fear shrinks when you turn toward it with courage instead of running away.",
        "counsel": "Fear magnifies shadows in the mind until you take action. Strength awakens the moment you face the challenge directly.",
        "actions": [
            "Name the exact worst-case outcome clearly — vague fear is always heavier than reality.",
            "Take one concrete step toward what you have been avoiding today.",
            "Steady your breath and remind yourself of past storms you already survived.",
        ],
        "promise": "Courage grows every time you act despite fear.",
    },
    "confusion": {
        "opening": "My dear friend, when every direction looks blurred, pause — clarity comes from stillness, not panic.",
        "counsel": "Overanalyzing every possible outcome paralyzes the intellect. Aligning with truth, duty, and long-term integrity makes the right step clear.",
        "actions": [
            "Write down your choices side by side with honest pros and cons.",
            "Ask which option aligns with your values rather than short-term comfort.",
            "Commit to one sensible next step and adjust as you learn.",
        ],
        "promise": "Clarity meets the sincere seeker who steps forward.",
    },
    "aalas": {
        "opening": "My dear friend, inertia grows heavier the longer you wait — momentum begins with just five honest minutes.",
        "counsel": "Waiting to 'feel motivated' keeps you trapped in tamas. Action itself generates energy, focus, and self-respect.",
        "actions": [
            "Set a 10-minute timer right now and start the smallest part of the task.",
            "Remove your phone from arm's reach while you work.",
            "Finish one concrete deliverable before checking messages.",
        ],
        "promise": "Discipline turns small daily starts into extraordinary results.",
    },
    "overthinking": {
        "opening": "My dear friend, your mind is running in circles because it wants certainty — let us bring it gently back home.",
        "counsel": "Unchecked thoughts replay the past or rehearse fear about the future. You become free when you observe thoughts instead of obeying every one.",
        "actions": [
            "Empty every looping thought onto paper for 3 minutes to clear your head.",
            "Shift immediately from mental rehearsal to one physical or practical task.",
            "Practice 5 minutes of slow breath awareness whenever spirals begin.",
        ],
        "promise": "Mastery of the mind brings unshakable inner peace.",
    },
    "pachtava": {
        "opening": "My dear friend, guilt over the past cannot rewrite yesterday — let wisdom replace self-punishment.",
        "counsel": "Holding onto shame keeps you chained to an old mistake. True repentance means learning the lesson cleanly and choosing better today.",
        "actions": [
            "Acknowledge the mistake honestly without drowning in self-hatred.",
            "Make amends or correct what can still be repaired.",
            "Use today's actions to prove to yourself that you have grown.",
        ],
        "promise": "A sincere turn toward righteousness purifies every past step.",
    },
    "neend": {
        "opening": "My dear friend, a restless body and overstimulated mind cannot find deep rest — restore rhythm gently.",
        "counsel": "Peaceful sleep and steady energy grow from balanced habits in food, work, and rest rather than forcing yourself through exhaustion.",
        "actions": [
            "Put screens away 45 minutes before bed and dim your room lights.",
            "Take 10 slow deep breaths lying down to release tension from your shoulders.",
            "Keep a consistent wake-up time tomorrow morning.",
        ],
        "promise": "Balance in daily rhythm restores clarity and peace.",
    },
    "rishta": {
        "opening": "My dear friend, relationship pain touches the deepest corners of the heart — handle this with both grace and self-respect.",
        "counsel": "Attachment demands control, while true wisdom offers compassion without losing inner balance. Every relationship tests our patience and clarity.",
        "actions": [
            "Pause reactive messages until your emotions settle.",
            "Communicate one honest boundary or feeling calmly and respectfully.",
            "Let go of trying to force someone else's change; focus on your own peace.",
        ],
        "promise": "Compassion paired with inner steadiness heals what force cannot.",
    },
    "motivation": {
        "opening": "My dear friend, low energy often strikes when you lose sight of why your effort matters — reconnect with your purpose.",
        "counsel": "Walking your own true path (svadharma) restores natural vitality far better than comparing yourself to anyone else.",
        "actions": [
            "Reconnect with the deeper reason behind your goal before starting.",
            "Complete one 15-minute win right now to reignite momentum.",
            "Stop measuring your pace against someone else's highlight reel.",
        ],
        "promise": "When you walk your true path, inner strength returns.",
    },
    "eershya": {
        "opening": "My dear friend, comparing your chapter to someone else's steals the joy of your own journey.",
        "counsel": "Jealousy narrows the heart and blinds you to your own unique gifts. Wishing others well frees your mind to build your own craft.",
        "actions": [
            "Limit scrolling through comparison triggers for the next 24 hours.",
            "List three strengths or milestones you have built yourself.",
            "Channel competitive energy into improving your own skill by 1% today.",
        ],
        "promise": "Freedom from envy opens the door to quiet confidence.",
    },
    "health": {
        "opening": "My dear friend, your body is the sacred temple through which you live and serve — care for it gently and consistently.",
        "counsel": "Harmony in nourishment, movement, and rest forms the foundation of both physical vitality and mental peace.",
        "actions": [
            "Choose simple, nourishing meals and drink plenty of water today.",
            "Move your body with a 20–30 minute walk or gentle stretching.",
            "Give yourself proper rest tonight without guilt.",
        ],
        "promise": "Small daily acts of care rebuild strength steadily.",
    },
    "udaas": {
        "opening": "My dear friend, sadness makes everything look heavier than it is — sit with me and breathe slowly.",
        "counsel": "Emotions rise and fall like waves on the ocean, while your deeper self remains whole beneath them. You will not stay in this valley forever.",
        "actions": [
            "Share what you feel honestly with someone you trust instead of bottling it up.",
            "Step outside for sunlight and fresh air for at least 10 minutes.",
            "Do one small kind gesture for someone else — service lifts heaviness.",
        ],
        "promise": "Light always returns to the heart that keeps going.",
    },
    "career": {
        "opening": "My dear friend, career uncertainty is heavy, yet your worth is far greater than any job title or exam score.",
        "counsel": "Lasting fulfillment comes from aligning your work with your genuine strengths and executing diligently without paralyzing fear.",
        "actions": [
            "Identify your top two strengths and match them to concrete roles or skills.",
            "Seek practical advice from one mentor or experienced peer this week.",
            "Follow a daily 90-minute skill and application routine without excuses.",
        ],
        "promise": "Steady skill and sincere effort create their own opportunities.",
    },
    "phone": {
        "opening": "My dear friend, endless scrolling quietly scatters your attention and leaves the mind tired — reclaim your focus.",
        "counsel": "Whatever you dwell upon repeatedly captures your desire and energy. Guarding your attention protects your peace.",
        "actions": [
            "Turn off non-essential notifications and set an app timer today.",
            "Keep your phone out of reach during your first hour after waking.",
            "Replace one scrolling session with reading, walking, or real rest.",
        ],
        "promise": "Mastering your attention restores clarity and freedom.",
    },
    "future": {
        "opening": "My dear friend, trying to solve next year's uncertainties all at once drains today's strength.",
        "counsel": "Future outcomes are shaped by today's steady presence. Handling today well is the surest way to protect tomorrow.",
        "actions": [
            "Define just one meaningful priority for today and finish it well.",
            "Separate what you can influence today from what is out of your hands.",
            "End your evening by noting one thing that went right today.",
        ],
        "promise": "Take care of today with sincerity, and tomorrow will unfold.",
    },
    "stuck": {
        "opening": "My dear friend, feeling stuck does not mean you have failed — it means your old approach needs renewal.",
        "counsel": "Lift yourself by your own steady effort rather than sinking into self-criticism. Your own mind becomes your strongest ally when disciplined.",
        "actions": [
            "Pick one tiny overdue task and finish it in the next 15 minutes.",
            "Change your environment or daily routine slightly to break stagnation.",
            "Ask honestly what truth or change you have been avoiding.",
        ],
        "promise": "One courageous step breaks months of stagnation.",
    },
    "nafrat": {
        "opening": "My dear friend, holding bitterness harms your own peace far more than the person who wronged you.",
        "counsel": "Hatred binds you to the very pain you want to escape. Choosing inner freedom does not excuse harm — it releases your own heart.",
        "actions": [
            "Notice when resentment replays old scenes and consciously step out.",
            "Maintain healthy boundaries without carrying malice.",
            "Focus your energy on building what is good in your own life.",
        ],
        "promise": "A heart free of malice becomes unshakably peaceful.",
    },
    "boring": {
        "opening": "My dear friend, emptiness often knocks when life becomes mechanical — bring presence and meaning back into your day.",
        "counsel": "Joy does not come from constant stimulation; it blooms when ordinary actions are done with awareness, curiosity, and purpose.",
        "actions": [
            "Learn or practice one creative or challenging skill for 20 minutes today.",
            "Connect meaningfully with someone rather than filling silence passively.",
            "Bring full attention to one daily routine without multitasking.",
        ],
        "promise": "Presence turns ordinary days into meaningful living.",
    },
    "focus": {
        "opening": "My dear friend, a wandering mind is natural — train it gently like a patient teacher, not an angry critic.",
        "counsel": "Concentration is built through repeated, calm return whenever attention drifts, paired with detachment from distractions.",
        "actions": [
            "Work in focused 25-minute single-task blocks with 5-minute breaks.",
            "Keep only one tab or notebook open in front of you.",
            "Whenever your mind wanders, calmly bring it back without frustration.",
        ],
        "promise": "Patient practice steadily tames even the most restless mind.",
    },
    "self_doubt": {
        "opening": "My dear friend, doubting yourself in tough moments does not erase your capability — remember how far you have already come.",
        "counsel": "No sincere effort toward growth is ever wasted. Even imperfect steps build resilience and wisdom beneath the surface.",
        "actions": [
            "Write down three real challenges you have already overcome.",
            "Replace harsh self-talk with the kindness you would offer a friend.",
            "Prove your capability to yourself through one small completed task today.",
        ],
        "promise": "Every sincere step forward is preserved and never lost.",
    },
    "anxiety": {
        "opening": "My dear friend, when your chest feels tight with restlessness, slow down — you are safe in this present breath.",
        "counsel": "Anxiety thrives on racing ahead into imagined danger. Grounding your breath and attention brings your mind back under steady guidance.",
        "actions": [
            "Practice 4-4-4-4 box breathing for 4 minutes to settle your pulse.",
            "Name three things you can see and feel around you right now.",
            "Pause caffeine or frantic news scrolling for the rest of the day.",
        ],
        "promise": "Stillness returns to the heart anchored in calm awareness.",
    },
    "shanti": {
        "opening": "My dear friend, true peace is not found by rearranging everything outside — it lives within a steady heart.",
        "counsel": "Lasting serenity belongs to the mind that rests in balance, free from constant craving and fear.",
        "actions": [
            "Sit silently for 5 minutes with slow, unhurried breathing.",
            "Let go of one argument or needless worry today.",
            "End your day in gratitude before going to sleep.",
        ],
        "promise": "Deep and lasting peace belongs to the steady mind.",
    },
    "life_purpose": {
        "opening": "My dear friend, asking what your life is truly meant for shows an awakened heart seeking real depth.",
        "counsel": "Your purpose is not merely collecting things; it is growing in wisdom, loving selflessly, and offering your unique gifts in service.",
        "actions": [
            "Notice which meaningful work makes you lose track of time while helping others.",
            "Spend 10 quiet minutes reflecting on the kind of character you want to embody.",
            "Live your values in small daily choices starting today.",
        ],
        "promise": "Walk in truth and service, and your path reveals itself.",
    },
    "karma": {
        "opening": "My dear friend, understanding karma frees you from both helplessness and anxiety over results.",
        "counsel": "You do not control every external outcome, yet you always control the quality, intention, and integrity of your action right now.",
        "actions": [
            "Give your undivided focus to the task in front of you.",
            "Release obsession over praise, comparison, or instant reward.",
            "Act with fairness and honesty even when no one is watching.",
        ],
        "promise": "Right action performed selflessly becomes your greatest strength.",
    },
    "bhakti": {
        "opening": "My dear friend, devotion is not rigid ritual — it is an open, loving heart walking with the Divine in daily life.",
        "counsel": "When you remember the Divine with sincerity and love, fear loosens its grip and ordinary life becomes sacred.",
        "actions": [
            "Offer a quiet moment of heartfelt gratitude every morning.",
            "Remember the Divine in small moments throughout your day, not only in crisis.",
            "See and treat others with genuine kindness and humility.",
        ],
        "promise": "Whoever turns to Me with wholehearted love is always held close.",
    },
    "moksha": {
        "opening": "My dear friend, reflecting on eternity puts passing worldly fears into true perspective.",
        "counsel": "The body changes through time, while the deeper soul remains untouched and eternal. Inner freedom begins when fear of loss loses its power.",
        "actions": [
            "Distinguish between temporary roles and your steady inner awareness.",
            "Release clinging to outcomes you cannot permanently hold.",
            "Practice daily stillness and selfless action.",
        ],
        "promise": "Inner freedom belongs to those who walk beyond fear and attachment.",
    },
    "dhyan": {
        "opening": "My dear friend, meditation is not forcing the mind blank — it is gently returning home every time it wanders.",
        "counsel": "A restless mind settles through patient, daily practice and quiet detachment, never through impatience with yourself.",
        "actions": [
            "Sit upright for 5–10 minutes at the same time every morning.",
            "Use the natural rhythm of your breath as a calm anchor.",
            "When thoughts drift, smile gently and return without self-judgment.",
        ],
        "promise": "Steady practice brings clarity, stillness, and wisdom.",
    },
}


# ──────────────────────────────────────────────────────────────
# MATCHING FUNCTION
# ──────────────────────────────────────────────────────────────

_MATCH_STOPWORDS = {
    "i", "am", "is", "are", "was", "were", "the", "a", "an", "to", "of", "and", "or",
    "in", "on", "at", "for", "with", "my", "me", "do", "what", "how", "why", "when",
    "who", "which", "best", "way", "life", "now", "this", "that", "it", "hai", "hain",
    "ho", "hoon", "ka", "ke", "ki", "ko", "se", "mein", "me", "par", "kya", "kaise",
}


def find_matched_problem(message: str) -> Optional[Dict[str, Any]]:
    """Find best matching problem using phrase and meaningful-word scoring (no stopword false hits)."""
    if not message:
        return None

    msg_lower = message.lower().strip()
    # Keep Devanagari combining marks (\u0900-\u097F) intact while stripping punctuation
    cleaned_msg = re.sub(r"[^\w\s\u0900-\u097F]", "", msg_lower)
    words = {w for w in cleaned_msg.split() if w not in _MATCH_STOPWORDS}

    best_score = 0
    best_data: Optional[Dict[str, Any]] = None

    for _, data in PROBLEM_DATABASE.items():
        score = 0
        for kw in data["keywords"]:
            if " " in kw:
                if kw in msg_lower and (
                    re.search(r"[\u0900-\u097F]", kw)
                    or re.search(r"\b" + re.escape(kw) + r"\b", msg_lower)
                ):
                    score += 10 + len(kw.split())
            else:
                if kw in words:
                    score += 6
                elif len(kw) >= 4 and not re.search(r"[\u0900-\u097F]", kw) and re.search(r"\b" + re.escape(kw), cleaned_msg):
                    score += 4
                elif len(kw) >= 3 and re.search(r"[\u0900-\u097F]", kw) and kw in cleaned_msg:
                    score += 5
        if score > best_score:
            best_score = score
            best_data = data

    return best_data if best_score > 0 else None


# ──────────────────────────────────────────────────────────────
# SHLOKA FETCH FUNCTION (backed by gita/gita knowledge base)
# ──────────────────────────────────────────────────────────────

_GITA_KB_CACHE: Optional[Dict[tuple, dict]] = None


def _get_gita_kb_map() -> Dict[tuple, dict]:
    global _GITA_KB_CACHE
    if _GITA_KB_CACHE is not None:
        return _GITA_KB_CACHE

    import json
    from pathlib import Path

    kb_path = Path(__file__).resolve().parent.parent / "data" / "gita_repo" / "gita_knowledge.json"
    mapping: Dict[tuple, dict] = {}
    if kb_path.exists():
        try:
            for row in json.loads(kb_path.read_text(encoding="utf-8")):
                if isinstance(row, dict) and row.get("chapter") and row.get("verse"):
                    mapping[(int(row["chapter"]), int(row["verse"]))] = row
        except Exception:
            pass
    _GITA_KB_CACHE = mapping
    return mapping


def _clean_hindi_arth(text: str) -> str:
    t = (text or "").replace("\xa0", " ").strip()
    t = re.sub(r"^\s*(?:।।|॥)\s*[\d०-९]+(?:\s*[.\-–—]+\s*[\d०-९]+)*\s*(?:।।|॥)\s*", "", t)
    t = re.sub(r"\s*(?:।।|॥)\s*[\d०-९]+(?:\s*[.\-–—]+\s*[\d०-९]+)*\s*(?:।।|॥)?\s*$", "", t)
    t = re.sub(r"\([^)]*टिप्पणी[^)]*\)", "", t)
    t = re.sub(r"\[[^\]]*टिप्पणी[^\]]*\]", "", t)
    t = re.sub(r"([\u0900-\u097F])ेे", r"\1े", t)
    return re.sub(r"\s+", " ", t).strip()


def get_shloka_details(chapter: int, verse: int) -> dict:
    """Fetch clean Sanskrit, Hindi translation, and English translation for Gita chapter.verse."""
    import logging
    logger = logging.getLogger(__name__)

    kb = _get_gita_kb_map()
    row = kb.get((int(chapter), int(verse)))
    if row:
        return {
            "sanskrit": (row.get("sanskrit") or "").strip(),
            "hindi_translation": _clean_hindi_arth(row.get("hindi") or ""),
            "english_translation": (row.get("english") or "").strip(),
            "transliteration": (row.get("transliteration") or "").strip(),
            "chapter_meaning": (row.get("chapter_meaning") or "").strip(),
        }

    try:
        from routes.bhagavad_gita_routes import _load_bhagavad_gita_chapter
        verses = _load_bhagavad_gita_chapter(chapter)
        for v in verses:
            if v.get("verse") == verse:
                translations = v.get("translations", {})
                hindi_preferred = [
                    "swami ramsukhdas",
                    "swami tejomayananda",
                    "sri harikrishnadas goenka"
                ]
                best_hindi = ""
                for key in hindi_preferred:
                    val = translations.get(key, "")
                    if val and "did not comment" not in val.lower() and len(val) > 10:
                        best_hindi = _clean_hindi_arth(val)
                        break
                if not best_hindi:
                    for _, val in translations.items():
                        if val and any('\u0900' <= char <= '\u097F' for char in val):
                            best_hindi = _clean_hindi_arth(val)
                            break

                return {
                    "sanskrit": v.get("text", "").strip(),
                    "hindi_translation": best_hindi,
                    "english_translation": "",
                    "transliteration": "",
                    "chapter_meaning": "",
                }
    except Exception as e:
        logger.error(f"Error loading shloka {chapter}.{verse}: {e}")
    return {
        "sanskrit": "",
        "hindi_translation": "",
        "english_translation": "",
        "transliteration": "",
        "chapter_meaning": "",
    }


# ──────────────────────────────────────────────────────────────
# REPLACE GITA REFERENCES
# ──────────────────────────────────────────────────────────────

def replace_gita_references(text: str) -> str:
    """Replace standalone (Gita X.Y) or (Adhyay X, Shlok Y) placeholders with clean Sanskrit + Arth."""
    pattern = r"(?:\((?:Gita|BG)\s+(\d+)\.(\d+)\)|\(Adhyay\s+(\d+),\s*Shlok\s+(\d+)\))"

    def replacer(match):
        ch = int(match.group(1) or match.group(3))
        v = int(match.group(2) or match.group(4))
        # Avoid duplicating if the response already includes an Arth: block immediately below
        tail = text[match.end():match.end() + 260]
        if re.search(r"^\s*\n+[^\n]*[\u0900-\u097F]", tail) and "Arth:" in tail:
            return f"(Gita {ch}.{v})"

        details = get_shloka_details(ch, v)
        sanskrit = details.get("sanskrit", "")
        hindi = details.get("hindi_translation", "")
        if not sanskrit and not hindi:
            return match.group(0)
        return f"(Gita {ch}.{v})\n{sanskrit}\n\nArth: {hindi}"

    return re.sub(pattern, replacer, text)


# ──────────────────────────────────────────────────────────────
# MAIN FUNCTION
# ──────────────────────────────────────────────────────────────

def _detect_reply_language(user_message: str) -> str:
    """Detect whether the user wrote in Devanagari Hindi ('hi'), Hinglish ('hinglish'), or English ('en')."""
    msg = (user_message or "").strip()
    if re.search(r"[\u0900-\u097F]", msg):
        return "hi"
    hinglish_markers = (
        r"\b(mujhe|mera|meri|mere|main|mai|hum|tum|aap|hai|hain|hoon|hu|ho|kya|kaise|kyu|kyon|"
        r"nahi|mat|karo|karu|karun|raha|rahi|rahe|gussa|pareshan|akela|darr|dar|chinta|shanti|"
        r"bechain|udaas|udas|aalas|paisa|karz|rishta|pyaar|dhokha|bhakti|dhyan|samajh|batao|bataiye|"
        r"karm|fal|maut|zindagi|jeevan|haar|jeet|koshish)\b"
    )
    if re.search(hinglish_markers, msg.lower()):
        return "hinglish"
    return "en"


def _build_persona_opening(user_message: str, mood: str, lang: str = "hinglish") -> str:
    msg = (user_message or "").lower().strip()
    is_greeting = bool(re.search(r"\b(hi|hello|hey|namaste|pranam|jai shri krishna|radhe)\b", msg)) and len(msg.split()) <= 4

    if lang == "en":
        if is_greeting:
            return "My dear friend, I am right here with you. Tell me openly what is weighing on your heart today."
        if mood == "Anxious":
            return "My dear friend, take a gentle breath — you do not have to carry this burden alone."
        if mood == "Confused":
            return "My dear friend, when the path feels foggy, pause and look through the lens of truth and duty."
        if mood == "Curious":
            return "My dear friend, that is a profound question — let us look directly into the wisdom of the Gita."
        return "My dear friend, I hear you deeply and walk beside you through every step."

    if lang == "hi":
        if is_greeting:
            return "हे मेरे प्रिय, मैं यहीं तुम्हारे साथ हूँ। निस्संकोच बताओ, आज मन में क्या चल रहा है?"
        if mood == "Anxious":
            return "हे मेरे प्रिय, मन को शांत करो — इस कठिन क्षण में तुम बिल्कुल अकेले नहीं हो।"
        if mood == "Confused":
            return "हे मेरे प्रिय, जब मार्ग धुंधला लगे तब स्थिर होकर सत्य और कर्तव्य को देखो।"
        if mood == "Curious":
            return "हे मेरे प्रिय, तुम्हारा यह प्रश्न अत्यंत गहन है — गीता के ज्ञान से इसका उत्तर समझो।"
        return "हे मेरे प्रिय, मैं तुम्हारी भावना को पूरी करुणा से सुन रहा हूँ।"

    if is_greeting:
        return "Hey mere bhakta! Main yahin hoon tumhare saath — dil khol kar batao, aaj mann mein kya chal raha hai?"
    if mood == "Anxious":
        return "Hey mere bhakta! Suno, ghabrao mat — main tumhare saath hoon, tum bilkul akele nahi ho."
    if mood == "Confused":
        return "Hey mere bhakta! Jab mann mein uljhan ho toh ruk kar sach dekho — main tumhe seedha raasta dikhata hoon."
    if mood == "Curious":
        return "Hey mere bhakta! Tumhara yeh prashn bahut gehra aur pyaara hai — Gita ke gyaan se iska satya samjho."
    return "Hey mere bhakta! Main tumhari baat poore prem aur dhyaan se sun raha hoon."


def _extract_recent_shloka_refs(history_messages: Optional[list]) -> set:
    refs = set()
    for m in (history_messages or [])[-6:]:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        content = m.get("content") or ""
        for ch_s, v_s in re.findall(r"(?:Gita|Adhyay)\s*(\d{1,2})[.,\s]+(?:Shlok\s*)?(\d{1,2})", content, re.I):
            refs.add((int(ch_s), int(v_s)))
    return refs


def _format_structured_reply(
    *,
    opening: str,
    ch: int,
    v: int,
    sanskrit: str,
    hindi_arth: str,
    english_meaning: str,
    counsel: str,
    actions: list,
    promise: str,
    lang: str,
) -> str:
    counsel_heading = (
        "**Krishna's Counsel**"
        if lang == "en"
        else ("**कृष्ण का संदेश**" if lang == "hi" else "**Krishna ka Sandesh**")
    )
    steps_heading = (
        "**3 Steps for Right Now**"
        if lang == "en"
        else ("**आज के ३ कदम**" if lang == "hi" else "**Aaj ke Kadam**")
    )
    closing_sign = "मैं सदैव तुम्हारे साथ हूँ!\nजय श्री कृष्ण! 🙏" if lang == "hi" else (
        "I am right here with you.\nJai Shri Krishna! 🙏" if lang == "en" else "Main hoon na!\nJai Shri Krishna! 🙏"
    )

    clean_steps = []
    for idx, step in enumerate(actions[:3], start=1):
        s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", str(step or "").strip())
        if s:
            clean_steps.append(f"{idx}. {s}")

    parts = [
        opening,
        "",
        f"(Gita {ch}.{v})",
        sanskrit,
        "",
        f"Arth: {hindi_arth}" if hindi_arth else "",
        f"Meaning: {english_meaning}" if (lang == "en" and english_meaning) else "",
        "",
        counsel_heading,
        counsel,
        "",
        steps_heading,
        "\n".join(clean_steps),
        "",
        promise,
        closing_sign,
    ]
    text = "\n".join(p for p in parts if p is not None)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


_CHAPTER_WISDOM_EN: Dict[int, Dict[str, Any]] = {
    1: {
        "counsel": "Like Arjuna at the start of battle, moral hesitation is natural when attachments clash with duty — step back to see the bigger picture before deciding.",
        "actions": [
            "Separate emotional overwhelm from the factual choices in front of you.",
            "Speak openly with someone wise rather than bottling up inner conflict.",
            "Wait until your breathing and mind settle before making a major commitment.",
        ],
    },
    2: {
        "counsel": "Chapter 2 teaches Sankhya and Yoga: distinguish what is permanent from passing highs and lows, and act steadily without fear of results.",
        "actions": [
            "Identify what is genuinely within your effort today and release the rest.",
            "Keep an even mind in both small wins and setbacks today.",
            "Commit to one steady duty without waiting for perfect conditions.",
        ],
    },
    3: {
        "counsel": "Karma Yoga shows that sincere, disciplined action in service of dharma purifies the mind far better than passive avoidance.",
        "actions": [
            "Complete one overdue responsibility today in a spirit of service.",
            "Replace self-centered worry with care for how your work helps others.",
            "Guard against selfish desire by choosing integrity over shortcuts.",
        ],
    },
    4: {
        "counsel": "True wisdom turns everyday work into sacred learning — approach life with humility, honest inquiry, and steady self-discipline.",
        "actions": [
            "Ask a thoughtful question or seek guidance where you feel uncertain.",
            "Treat today's routine task as an offering of excellence, not a chore.",
            "Reflect on one lesson a recent challenge taught you.",
        ],
    },
    5: {
        "counsel": "Inner renunciation does not mean quitting life; it means acting wholeheartedly while staying inwardly calm and unburdened by ego.",
        "actions": [
            "Do your next task without attaching your self-worth to praise or blame.",
            "See the same quiet dignity in everyone you meet today.",
            "Take 5 quiet minutes to release resentment or comparison.",
        ],
    },
    6: {
        "counsel": "Dhyana Yoga reminds you that your own mind is your greatest friend when trained patiently through steady practice and balance.",
        "actions": [
            "Sit upright for 5–10 minutes and return wandering thoughts gently to your breath.",
            "Keep moderation in food, screens, work, and sleep today.",
            "Lift yourself with encouragement instead of harsh self-criticism.",
        ],
    },
    7: {
        "counsel": "Recognizing the Divine thread weaving through every experience transforms fear and confusion into quiet trust.",
        "actions": [
            "Notice three quiet moments of grace or support in your day.",
            "Act with sincerity knowing nothing good is invisible to the Divine.",
            "Choose gratitude over complaint when things feel uncertain.",
        ],
    },
    8: {
        "counsel": "What you repeatedly dwell on shapes your character and destiny — train your attention toward courage, clarity, and remembrance.",
        "actions": [
            "Begin and end your day with one calm, uplifting thought rather than scrolling.",
            "Practice steady remembrance of your highest values during stressful moments.",
            "Stay consistent in small daily habits that strengthen your character.",
        ],
    },
    9: {
        "counsel": "Devotion is simple and accessible to everyone: whatever honest work or care you offer with a pure heart becomes sacred.",
        "actions": [
            "Offer your current effort wholeheartedly instead of doubting whether it is enough.",
            "Let go of guilt over the past and take one sincere step forward today.",
            "Practice kindness without expecting recognition.",
        ],
    },
    10: {
        "counsel": "Every spark of wisdom, courage, and beauty reflects a deeper infinite source — honor the strengths within yourself and others.",
        "actions": [
            "Appreciate one genuine strength you can put to good use today.",
            "Admire excellence in others without falling into jealousy.",
            "Use your talents thoughtfully to uplift your surroundings.",
        ],
    },
    11: {
        "counsel": "Seeing life's vast cosmic order humbles the ego and frees you to become a fearless, compassionate instrument of good.",
        "actions": [
            "Release the illusion that you must control every outcome alone.",
            "Act with humility and courage on the duty right in front of you.",
            "Meet uncertainty with reverence rather than panic.",
        ],
    },
    12: {
        "counsel": "The path of Bhakti unites steady practice, wisdom, and a gentle heart free from malice — compassion is strength in action.",
        "actions": [
            "Respond patiently to someone difficult today without carrying bitterness.",
            "Stay balanced whether circumstances feel flattering or frustrating.",
            "Let humility and goodwill guide your words.",
        ],
    },
    13: {
        "counsel": "You are the calm witness behind changing thoughts and circumstances — knowing the difference brings deep inner freedom.",
        "actions": [
            "Observe a strong emotion for 30 seconds before acting on it.",
            "Practice honesty, non-harm, and simplicity in one decision today.",
            "Remember that passing difficulties do not define your deeper self.",
        ],
    },
    14: {
        "counsel": "Notice which quality drives your mood right now — inertia (tamas), restless craving (rajas), or calm clarity (sattva) — and gently rise toward clarity.",
        "actions": [
            "Swap one heavy or overstimulating habit today for fresh air, clean food, or quiet reading.",
            "Slow down frantic multitasking and finish one thing cleanly.",
            "Stay steady and observant when moods fluctuate.",
        ],
    },
    15: {
        "counsel": "True nourishment comes from staying rooted in timeless wisdom rather than chasing fleeting shadows of validation.",
        "actions": [
            "Detach from one unnecessary distraction that drains your energy.",
            "Reconnect with what genuinely matters to your character and family.",
            "Spend a few quiet minutes in gratitude and reflection.",
        ],
    },
    16: {
        "counsel": "Cultivating fearlessness, truthfulness, gentleness, and self-restraint builds a life of quiet dignity and strength.",
        "actions": [
            "Choose truth and calm restraint in a moment where anger or ego tempts you.",
            "Do one quiet act of generosity without announcing it.",
            "Speak gently and honestly in your conversations today.",
        ],
    },
    17: {
        "counsel": "True discipline shows in everyday life — caring for your body, speaking truthfully and kindly, and keeping your mind calm and pure.",
        "actions": [
            "Speak only words that are both truthful and genuinely helpful today.",
            "Honor your body with simple nourishment and proper rest.",
            "Keep your motives clean rather than acting only for show.",
        ],
    },
    18: {
        "counsel": "The culmination of the Gita unites your natural strengths, fearless duty, clarity of intellect, and surrender — do your part with wholehearted trust.",
        "actions": [
            "Align your daily work with your real strengths rather than copying others.",
            "Think clearly, decide bravely, and give your best without crippling anxiety.",
            "Trust the journey after you have done your honest best.",
        ],
    },
}


def _build_rag_guidance(ch: int, ch_theme: str, lang: str, mood: str) -> tuple:
    """Build chapter-grounded counsel, 3 actions, and promise for RAG-retrieved verses."""
    if lang == "en":
        pack = _CHAPTER_WISDOM_EN.get(ch, _CHAPTER_WISDOM_EN[2])
        counsel = pack["counsel"]
        if mood == "Anxious":
            counsel = f"{counsel} Take one calm breath — you do not have to solve everything at once."
        elif mood == "Confused":
            counsel = f"{counsel} Let clear values guide your next step rather than momentary doubt."
        actions = list(pack["actions"])
        promise = "Walk forward with steady faith — no sincere step is ever lost."
        return counsel, actions, promise

    if lang == "hi":
        pack_hi = {
            "counsel": f"श्रीमद्भगवद्गीता के इस अध्याय ({ch_theme or 'गीता ज्ञान'}) का सार यही है कि शांत विवेक, धैर्य और निष्ठा से किया गया कर्म हर उलझन से बाहर निकालता है।",
            "actions": [
                "आज के सबसे आवश्यक कर्तव्य को शांत और एकाग्र मन से पूरा करें।",
                "निर्णय या प्रतिक्रिया से पहले कुछ पल रुककर सत्य और विवेक को चुनें।",
                "परिणाम की चिंता छोड़कर अपने प्रयास में निरंतरता बनाए रखें।",
            ],
            "promise": "निष्ठा और श्रद्धा से बढ़ाया गया हर कदम सदा सुरक्षित रहता है।",
        }
        return pack_hi["counsel"], pack_hi["actions"], pack_hi["promise"]

    # Hinglish
    en_pack = _CHAPTER_WISDOM_EN.get(ch, _CHAPTER_WISDOM_EN[2])
    counsel = f"Is shlok ({ch_theme or f'Adhyay {ch}'}) ka saar yeh hai ki {en_pack['counsel'][0].lower() + en_pack['counsel'][1:]}"
    if mood == "Anxious":
        counsel = "Apne mann par bojh mat rakho — jo tumhare bas mein hai woh shanti se karo, baaki mujh par chhod do."
    elif mood == "Confused":
        counsel = f"Jab uljhan ho toh {ch_theme or 'Gita ke vivek'} ko saamne rakho — sahi aur galat apne aap saaf ho jayega."
    actions = [
        f"Adhyay {ch} ke is sandesh ko aaj ke apne ek asli kaam mein utaaro",
        "Kisi bhi tezi ya gusse mein faisla lene se pehle 1 minute shant saans lo",
        "Apna karm imaandaari se karo aur parinaam ki ghabrahat chhod do",
    ]
    promise = "Har mod par main tumhare saath khada hoon."
    return counsel, actions, promise


def get_gita_solution(
    user_message: str,
    mood: str = "Neutral",
    history_messages: Optional[list] = None,
) -> Dict[str, Any]:
    """
    Build a grounded, structured, non-repetitive Krishna response using:
    1) PROBLEM_DATABASE for curated life-problem guidance, or
    2) gita/gita hybrid BM25 retrieval across all 701 shlokas, avoiding recently repeated shlokas.
    """
    lang = _detect_reply_language(user_message)
    recent_refs = _extract_recent_shloka_refs(history_messages)
    matched_data = find_matched_problem(user_message)

    # Rotate shloka to topic's alternate/promise shloka if primary was just used — never drop the matched topic itself!
    selected_shlok_ref = matched_data.get("shlok", "Gita 2.47") if matched_data else None
    if matched_data and selected_shlok_ref:
        m_ref = re.search(r"(\d+)\.(\d+)", selected_shlok_ref)
        cur_ref = (int(m_ref.group(1)), int(m_ref.group(2))) if m_ref else None
        if cur_ref and cur_ref in recent_refs:
            alt_ref_str = matched_data.get("promise_shlok", "")
            alt_m = re.search(r"(\d+)\.(\d+)", alt_ref_str)
            if alt_m and (int(alt_m.group(1)), int(alt_m.group(2))) not in recent_refs:
                selected_shlok_ref = alt_ref_str

    if matched_data:
        shlok_ref = selected_shlok_ref or matched_data.get("shlok", "Gita 2.47")
        m_ref = re.search(r"(\d+)\.(\d+)", shlok_ref)
        ch, v = (int(m_ref.group(1)), int(m_ref.group(2))) if m_ref else (2, 47)
        details = get_shloka_details(ch, v)
        sanskrit = details.get("sanskrit", "")
        hindi_arth = details.get("hindi_translation") or matched_data.get("detailed_meaning", "")
        english_meaning = details.get("english_translation", "")

        if lang == "en":
            en_pack = _TOPIC_EN_COUNSEL.get(matched_data.get("key", ""), {})
            opening = matched_data.get("explanation_en") or en_pack.get("opening") or _build_persona_opening(user_message, mood, lang="en")
            counsel = matched_data.get("relevance_en") or en_pack.get("counsel") or (
                "Apply this wisdom steadily through honest, balanced effort rather than letting anxiety dictate your choices."
            )
            actions = matched_data.get("actions_en") or en_pack.get("actions") or [
                "Pause for 3 deep breaths and calm the noise in your mind.",
                "Isolate the one small step within your control right now.",
                "Act with full sincerity and release anxiety over the result.",
            ]
            promise = en_pack.get("promise") or (
                "No sincere effort is ever wasted on the path of dharma."
                if matched_data.get("key") == "failure"
                else "Keep walking steadily — every sincere step is protected."
            )
        elif lang == "hi" and matched_data.get("relevance_hi") and matched_data.get("actions_hi"):
            opening = matched_data.get("explanation_hi") or _build_persona_opening(user_message, mood, lang="hi")
            counsel = matched_data["relevance_hi"]
            actions = matched_data["actions_hi"][:3]
            promise = matched_data.get("promise_hi") or "निरंतर धैर्य और निष्ठा से हर पथ सरल हो जाता है।"
        else:
            # Keep script consistent (Hinglish body + Hinglish headings) when no Devanagari counsel exists
            reply_lang = "hinglish" if lang == "hi" else lang
            expl = matched_data.get("explanation", "")
            if expl.startswith("Yeh shlok tab aaya"):
                opening = _build_persona_opening(user_message, mood, lang=reply_lang)
            else:
                opening = expl
            counsel = matched_data.get("relevance", "")
            actions = matched_data.get("actions", [])[:3]
            promise = matched_data.get("promise_meaning", "")
            lang = reply_lang

        response_text = _format_structured_reply(
            opening=opening,
            ch=ch,
            v=v,
            sanskrit=sanskrit,
            hindi_arth=hindi_arth,
            english_meaning=english_meaning,
            counsel=counsel,
            actions=actions,
            promise=promise,
            lang=lang,
        )
        return {
            "matched": True,
            "problem_key": matched_data.get("key", "unknown"),
            "response": response_text,
            "shlok": f"Gita {ch}.{v}",
            "actions": actions,
            "promise": promise,
        }

    # Retrieve best matching shloka across all 701 gita/gita verses
    from services.krishna_rag_service import retrieve_relevant_shlokas

    shlokas = retrieve_relevant_shlokas(user_message, top_k=3, exclude_refs=recent_refs)
    if not shlokas:
        shlokas = retrieve_relevant_shlokas("peace mind duty wisdom strength", top_k=3, exclude_refs=recent_refs)

    opening = _build_persona_opening(user_message, mood, lang=lang)

    if shlokas:
        top = shlokas[0]
        ch = int(top["chapter"])
        v = int(top["verse"])
        details = get_shloka_details(ch, v)
        sanskrit = details.get("sanskrit") or top.get("text", "")
        hindi_arth = details.get("hindi_translation") or top.get("hindi", "")
        english_meaning = details.get("english_translation") or top.get("translation", "")
        ch_theme = details.get("chapter_meaning", "")

        counsel, actions, promise = _build_rag_guidance(ch, ch_theme, lang, mood)

        response_text = _format_structured_reply(
            opening=opening,
            ch=ch,
            v=v,
            sanskrit=sanskrit,
            hindi_arth=hindi_arth,
            english_meaning=english_meaning,
            counsel=counsel,
            actions=actions,
            promise=promise,
            lang=lang,
        )
        return {
            "matched": True,
            "problem_key": f"rag_{ch}_{v}",
            "response": response_text,
            "shlok": f"Gita {ch}.{v}",
            "actions": actions,
            "promise": promise,
        }

    # Ultimate safe fallback (6.15)
    details = get_shloka_details(6, 15)
    actions = [
        "Sit quietly for 5 minutes and steady your breathing.",
        "Offer your worries to the Divine and focus on one calm step.",
    ] if lang == "en" else [
        "5 minute shant baith kar gehri saans lo aur mera naam smaran karo",
        "Apne mann ka bojh mujhe saunp kar ek sahi kadam uthao",
    ]
    response_text = _format_structured_reply(
        opening=opening,
        ch=6,
        v=15,
        sanskrit=details.get("sanskrit", ""),
        hindi_arth=details.get("hindi_translation", "Jo mujhme mann lagata hai, use param shanti milti hai."),
        english_meaning=details.get("english_translation", ""),
        counsel="Peace returns when the restless mind is gently brought back to stillness.",
        actions=actions,
        promise="Everlasting peace belongs to the steady heart.",
        lang=lang,
    )
    return {
        "matched": False,
        "problem_key": None,
        "response": response_text,
        "shlok": "Gita 6.15",
        "actions": actions,
        "promise": "Jo mujhme mann lagata hai, use param shanti milti hai",
    }


# ──────────────────────────────────────────────────────────────
# TEST
# ──────────────────────────────────────────────────────────────

def test_solution():
    test_messages = [
        "gussa aa raha hai",
        "mujhe tension hai",
        "paise ki tension ho rahi hai",
        "main akela feel kar raha hoon",
        "dar lag raha hai",
        "uthne mein problem ho rha hai",
        "subha uthne mein problem ho rha hai",
        "mera mann bahut bhatakta hai",
        "can you give peaceful advice",
        "hello",
    ]
    
    for msg in test_messages:
        print(f"\n{'='*60}")
        print(f"User: {msg}")
        print(f"{'='*60}")
        result = get_gita_solution(msg)
        print(result["response"])
        print(f"\n✓ Matched: {result['matched']} | Problem: {result['problem_key']}")


if __name__ == "__main__":
    test_solution()