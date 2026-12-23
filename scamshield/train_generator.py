"""Synthetic ScamShield training data.

Every fraud record is composed from a hook (the story), a request (what the sender wants), optional pressure and an
optional organisation claim. Class, techniques and action follow from those parts using the labelling guide's priority
rules, so the four targets stay consistent. Legitimate and promotional records come from their own template families,
including hard negatives (OTP notices, real delivery updates, promos with links, scam warnings, noise-only text).
"""
import random
import re
import string

MFS = ["bKash", "Nagad", "Rocket", "Upay", "mCash", "SureCash", "Tap", "OK Wallet", "Pathao Pay", "CellFin"]
MFS_BN = {"bKash": "বিকাশ", "Nagad": "নগদ", "Rocket": "রকেট", "Upay": "উপায়"}
BANKS = ["Dutch-Bangla Bank", "DBBL", "BRAC Bank", "City Bank", "EBL", "UCB", "Prime Bank", "Islami Bank", "Sonali Bank",
         "Standard Chartered", "Mutual Trust Bank", "Pubali Bank", "Jamuna Bank", "Bank Asia", "Southeast Bank", "AB Bank"]
TELCOS = ["Grameenphone", "GP", "Robi", "Banglalink", "Airtel", "Teletalk", "Skitto"]
COURIERS = ["Pathao Courier", "Sundarban Courier", "SA Paribahan", "RedX", "Steadfast", "Paperfly", "eCourier", "DHL",
            "FedEx", "Janani Courier", "Karatoa Courier", "Sheba Delivery", "Delivery Tiger", "Bangladesh Post Office"]
SHOPS = ["Daraz", "Chaldal", "Foodpanda", "Shwapno", "Aarong", "Bata", "Pickaboo", "Star Tech", "Yellow", "Apex",
         "Walton", "Rokomari", "Othoba", "Agora", "Meena Bazar", "Sailor", "Le Reve", "Ryans", "Shajgoj", "Evaly"]
UTILITIES = ["DESCO", "DPDC", "NESCO", "BREB", "Palli Bidyut", "WASA", "Titas Gas", "BTCL", "Karnaphuli Gas"]
GOV = ["Bangladesh Bank", "BTRC", "NBR", "Election Commission", "Passport Office", "Social Welfare Department",
       "Ministry of Education", "Dhaka North City Corporation", "Bangladesh Police", "Customs House"]
EMPLOYERS = ["Unilever Bangladesh", "BRAC", "Walton", "Pran-RFL", "Square Group", "ACI", "Bashundhara Group", "Akij Group",
             "Grameenphone", "Robi", "Daraz", "Amazon", "Upwork", "Fiverr", "Bdjobs", "Beximco", "Meghna Group"]
NAMES = ["Rahim", "Karim", "Nusrat", "Sadia", "Tanvir", "Farhan", "Ayesha", "Lisa", "David", "Michael", "Ahmed", "Rafi",
         "Mitu", "Jamal", "Sumaiya", "Arif", "Tania", "Shuvo", "Imran", "Riya", "Nabil", "Sabbir", "Priya", "Hasan"]
CITIES = ["Dhaka", "Chattogram", "Sylhet", "Khulna", "Rajshahi", "Barishal", "Rangpur", "Mymensingh", "Gazipur",
          "Narayanganj", "Cumilla", "Bogura"]
AREAS = ["Mirpur", "Uttara", "Dhanmondi", "Gulshan", "Banani", "Mohammadpur", "Motijheel", "Bashundhara", "Badda",
         "Jatrabari", "Farmgate", "Tejgaon", "Kamalapur", "Agrabad", "Zindabazar"]
SCAM_TLDS = ["top", "xyz", "site", "link", "online", "click", "info", "live", "shop", "icu", "buzz", "cfd", "rest"]
SCAM_PATHS = ["verify", "claim", "kyc", "update", "pay", "track", "confirm", "login", "secure", "gift", "reward", "bd"]
SYL = ["zen", "tro", "qui", "box", "nex", "ora", "lin", "pay", "max", "vel", "kor", "sha", "ban", "ty", "mo", "ri",
       "flex", "go", "pro", "dex", "nova", "tel", "ex", "sky"]


def fake_brand(rng, kind):
    """Invented brands so the model does not tie a class to a known name."""
    stem = "".join(rng.choice(SYL) for _ in range(rng.randint(2, 3))).capitalize()
    suffix = {"mfs": ["Pay", "Cash", "Wallet", ""], "bank": [" Bank", " Bank PLC", " Finance"],
              "courier": [" Courier", " Express", " Logistics", " Parcel"], "shop": ["", " Mart", " Shop", ".com"],
              "telco": [" Mobile", " Telecom"], "employer": [" Ltd", " Group", " International", " BD"]}[kind]
    return stem + rng.choice(suffix)


class Slots(dict):
    """Lazy template values: each placeholder is drawn once per record and reused."""

    def __init__(self, rng, **fixed):
        super().__init__(fixed)
        self.rng = rng

    def __missing__(self, key):
        self[key] = value = self.make(key)
        return value

    def make(self, key):
        r = self.rng
        known = r.random() < 0.8
        if key == "mfs":
            return r.choice(MFS) if known else fake_brand(r, "mfs")
        if key == "bank":
            return r.choice(BANKS) if known else fake_brand(r, "bank")
        if key == "telco":
            return r.choice(TELCOS) if known else fake_brand(r, "telco")
        if key == "courier":
            return r.choice(COURIERS) if known else fake_brand(r, "courier")
        if key == "shop":
            return r.choice(SHOPS) if known else fake_brand(r, "shop")
        if key == "employer":
            return r.choice(EMPLOYERS) if known else fake_brand(r, "employer")
        if key == "util":
            return r.choice(UTILITIES)
        if key == "gov":
            return r.choice(GOV)
        if key == "org":
            return self[r.choice(["mfs", "bank", "telco", "shop", "mfs"])]
        if key in ("name", "name2"):
            return r.choice(NAMES)
        if key == "city":
            return r.choice(CITIES)
        if key == "area":
            return r.choice(AREAS)
        if key in ("amt", "amt2", "fee", "big"):
            pools = {"amt": [50, 100, 200, 300, 500, 700, 1000, 1200, 1500, 2000, 2500, 3000, 5000, 8000, 10000],
                     "amt2": [143, 540, 1240, 2540, 3870, 7815, 12400, 18540, 25230, 61200],
                     "fee": [20, 30, 45, 50, 60, 99, 120, 150, 200, 250, 300, 500, 850, 1200, 1850, 2000, 3500],
                     "big": [5000, 10000, 15000, 20000, 25000, 50000, 100000, 500000]}
            return f"{r.choice(pools[key]):,}"
        if key == "pct":
            return str(r.choice([10, 15, 20, 25, 30, 40, 50, 60, 70]))
        if key == "otp":
            return "".join(r.choice(string.digits) for _ in range(r.choice([4, 6, 6, 6])))
        if key in ("trx", "code", "pid", "oid"):
            n = {"trx": 10, "code": 6, "pid": 7, "oid": 8}[key]
            pre = {"pid": r.choice(["SP", "SC", "RX", "PF", "EC", "DH", "CN", ""]), "oid": r.choice(["#", "DZ", "#", ""])}
            body = "".join(r.choice(string.ascii_uppercase + string.digits) for _ in range(n))
            return pre.get(key, "") + (body if key != "oid" else body[:6])
        if key == "acc":
            return "XXXX" + "".join(r.choice(string.digits) for _ in range(4))
        if key == "phone":
            return r.choice(["01XXXXXXXXX", "+8801XXXXXXXXX", "017XXXXXX" + str(r.randint(10, 99)),
                             "+880 019XXXXXX" + str(r.randint(10, 99)), "018XXXXXXXX", "09611-XXXXXX"])
        if key == "hotline":
            return r.choice(["16247", "16167", "16216", "16236", "16234", "121", "123", "16345", "09612-XXXXXX"])
        if key == "dial":
            return r.choice(["*247#", "*167#", "*322#", "*121*3#", "*123*1#", "*212#", "*566#"])
        if key == "date":
            return f"{r.randint(1, 28)} {r.choice(['Nov', 'Dec', 'Jan', 'Oct'])}"
        if key == "time":
            return f"{r.randint(1, 12)} {r.choice(['AM', 'PM'])}"
        if key == "hours":
            return str(r.choice([1, 2, 3, 6, 12, 24, 48]))
        if key == "mins":
            return str(r.choice([2, 3, 5, 10]))
        if key == "gb":
            return str(r.choice([1, 2, 5, 10, 15, 20, 30, 40]))
        if key == "prize":
            return r.choice(["an iPhone 15", "a Toyota car", "a smartphone", "a motorbike", "a laptop", "a gold necklace",
                             "Tk " + self["big"], "a Umrah ticket", "a refrigerator", "a smart TV"])
        if key == "scamlink":
            host = r.choice([self.brand_slug(), "bd", "secure", "my", "win", "bdgov"])
            host = f"{host}-{r.choice(SCAM_PATHS)}" if r.random() < 0.7 else host + str(r.randint(1, 99))
            path = r.choice(["", "/" + r.choice(SCAM_PATHS), "/" + r.choice(SCAM_PATHS) + "?id=" + str(r.randint(100, 999))])
            if r.random() < 0.12:
                return r.choice(["hxxps://bit[.]ly/", "hxxps://tinyurl[.]com/", "hxxps://t[.]me/"]) + "".join(
                    r.choice(string.ascii_lowercase + string.digits) for _ in range(6))
            return f"{r.choice(['hxxps', 'hxxp'])}://{host}[.]{r.choice(SCAM_TLDS)}{path}"
        if key == "goodlink":
            slug = self.brand_slug()
            return f"https://{r.choice(['', 'www[.]', 'app[.]'])}{slug}[.]{r.choice(['com', 'com[.]bd', 'com[.]bd', 'org[.]bd', 'gov[.]bd'])}" \
                   + r.choice(["", "/track", "/offer", "/bill", "/help"])
        if key == "group":
            return r.choice(["WhatsApp", "Telegram", "IMO", "Facebook group", "Viber"])
        if key == "app":
            return r.choice(["AnyDesk", "TeamViewer", "QuickSupport", "the support app", "our earning app", "the bonus app"])
        raise KeyError(key)

    def brand_slug(self):
        for k in ("mfs", "courier", "shop", "bank", "telco", "employer", "org"):
            if k in self:
                return self[k].lower().replace(" ", "").replace("-", "").replace(".", "")
        return self.rng.choice(["bkash", "nagad", "daraz", "gp", "robi", "courier", "parcel", "bd"])


def fill(rng, template, slots):
    text = template.format_map(slots)
    return to_bangla_digits(text) if any("ঀ" <= ch <= "৿" for ch in text) and rng.random() < 0.7 else text


def to_bangla_digits(text):
    return text.translate(str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯"))


# --------------------------------------------------------------------------------------------------------------------
# Fraud parts. Each hook: (family, templates, claims_org). Templates are mixed English / Banglish / Bangla.
# --------------------------------------------------------------------------------------------------------------------
HOOKS = {
    # class 1: account / credential stories
    "account": [
        ("kyc", ["Dear {mfs} user, your KYC is incomplete.", "{mfs}: Apnar account er KYC update kora hoyni.",
                 "প্রিয় গ্রাহক, আপনার {mfs} অ্যাকাউন্টের KYC হালনাগাদ করা হয়নি।", "{mfs} Notice: KYC verification pending for your wallet."], True),
        ("blocked", ["{mfs} Alert: your account has been temporarily blocked.", "Apnar {mfs} account block kora hoyeche.",
                     "আপনার {mfs} অ্যাকাউন্ট সাময়িকভাবে বন্ধ করা হয়েছে।", "{bank}: Your debit card has been suspended due to suspicious activity.",
                     "{bank} card ending {acc} has been flagged."], True),
        ("login", ["{mfs} Helpline: unusual login detected on your account.", "Apnar {mfs} account e notun device theke login hoyeche.",
                   "{bank} security: someone tried to access your internet banking."], True),
        ("limit", ["Dear {mfs} customer, your wallet limit upgrade has been approved.", "{mfs} theke bolchi, apnar limit barano hobe.",
                   "আপনার {mfs} লেনদেন সীমা বাড়ানো হবে।"], True),
        ("pin_expiry", ["Your {mfs} PIN will expire today.", "Apnar {mfs} PIN er meyad shesh hoye jacche.", "আপনার {mfs} পিনের মেয়াদ আজ শেষ হবে।"], True),
        ("refund", ["{shop} refund team: a refund of Tk {amt} is pending for you.", "Dear {mfs} customer, a pending refund of Tk {amt} is waiting for you.",
                    "{shop} theke bolchi, apnar order er Tk {amt} refund ache."], True),
        ("sim", ["{telco}: Your SIM will be deactivated due to incomplete registration.", "Apnar {telco} SIM ajke bondho hoye jabe, biometric update lagbe.",
                 "আপনার {telco} সিম বন্ধ হয়ে যাবে।", "{gov}: your NID information mismatch found."], True),
        ("wrong_txn", ["Notice: a wrong transaction of Tk {amt} was made from your account.", "{bank}: a transaction of Tk {big} is under review on your account."], True),
        ("bonus", ["{mfs} bonus: apni Tk {amt} bonus peyechen.", "Congratulations! You received a {mfs} loyalty bonus of Tk {amt}."], True),
        ("support", ["This is {bank} customer care.", "Ami {mfs} customer service theke bolchi.", "{mfs} head office theke call korchi.",
                     "আমি {mfs} কাস্টমার কেয়ার থেকে বলছি।"], True),
        ("generic_acct", ["Your account will be closed.", "Apnar account e ekta somossa hoyeche.", "আপনার অ্যাকাউন্টে সমস্যা হয়েছে।",
                          "Your wallet has been selected for verification."], False),
    ],
    "mistaken": [
        ("mistaken", ["Ami agent, bhul number-e taka pathaisi.", "Bhai, vul kore Tk {amt} apnar number e chole gese.",
                      "Hi, I accidentally sent Tk {amt} to your number.", "ভুল করে আপনার নম্বরে {amt} টাকা চলে গেছে।",
                      "Apu ekta bhul hoye geche, amar {amt} taka apnar {mfs} e chole gese.", "Assalamu alaikum, ami {mfs} agent. Vul e apnar number e {amt} taka gese."], True),
    ],
    "relative": [
        ("relative", ["Mama ami bipode porechi.", "Bhai ami hospital e, emergency.", "Hi it's me, I lost my phone.",
                      "Ammu, amar phone hariye geche, eta notun number.", "Dost, ekta bipode porchi."], False),
    ],
    # class 2: prize / reward
    "prize": [
        ("lottery", ["Congratulations! Apnar number ti {telco} lucky draw te select hoyeche.", "You have won {prize} in the {org} anniversary lucky draw!",
                     "Apni {big} taka jitechen!", "অভিনন্দন! আপনি {big} টাকা পুরস্কার জিতেছেন।", "Your mobile number won {prize} in our Eid raffle."], True),
        ("cashback", ["You won cashback of Tk {amt}!", "{mfs} Eid Bonus: You won cashback Tk {amt}!", "অভিনন্দন! আপনি {amt} টাকা ক্যাশব্যাক জিতেছেন।",
                      "Apni Tk {amt} cashback peyechen!"], True),
        ("gift", ["Free {gb}GB data gift from {telco} for you!", "{shop} anniversary gift: answer 3 questions and win a Tk {amt} voucher.",
                  "You have been selected for our customer loyalty reward.", "Free gift for our lucky customer: {prize}."], True),
        ("spin", ["{mfs} anniversary: spin and win Tk {big}!", "Spin the wheel and win {prize}!", "Lucky spin e jitun Tk {big}!"], True),
        ("gift_parcel", ["A friend abroad sent you a gift worth {big} taka, held at customs.", "Apnar jonno ekta gift parcel esheche, customs e atke ache.",
                         "You have a gift box from London waiting at customs."], False),
    ],
    # class 4: delivery
    "parcel": [
        ("held", ["{courier}: Parcel {pid} held at {area} hub.", "Apnar parcel atke ase.", "আপনার পার্সেল আটকে আছে।",
                  "{courier}: Your parcel {pid} is on hold."], True),
        ("customs", ["Customs hold: your parcel from China needs duty clearance.", "Your package from {city} airport is pending customs clearance.",
                     "{courier}: International shipment {pid} requires import duty."], True),
        ("failed", ["Delivery attempt failed.", "We could not deliver your parcel {pid}.", "{courier}: Your parcel could not be delivered.",
                    "Apnar parcel deliver kora jayni."], True),
        ("address", ["{courier}: Apnar parcel er address vul.", "Courier notice: package {pid} requires address confirmation.",
                     "Your shipment address is incomplete."], True),
        ("abroad", ["Hello, this is {courier}. You have a package from Malaysia.", "{courier} theke bolchi, apnar nam e ekta parcel esheche."], True),
    ],
    # class 3: job / investment
    "job": [
        ("wfh", ["Ghor bose din e {amt} taka income.", "Work from home and earn Tk {amt} daily.", "ঘরে বসে প্রতিদিন {amt} টাকা আয় করুন।",
                 "Part-time job: earn Tk {amt} per day with your phone."], False),
        ("task", ["Facebook page like korle protek like e 5 taka.", "Like YouTube videos, earn Tk {fee} per task.",
                  "Task: buy products on {shop} via our link, we refund + {pct}% commission.", "Review dile per review Tk {fee}.",
                  "প্রতিটি টাস্ক সম্পূর্ণ করলে {fee} টাকা।"], False),
        ("offer", ["Congratulations, you are selected for Data Entry Officer at {employer}.", "{employer} e lok niche! Beton {big} taka, ghor theke kaj.",
                   "Hi, I saw your CV on Bdjobs. We have a work-from-home position at {employer}.", "{employer} এ লোক নিচ্ছে! বেতন {big} টাকা।",
                   "HR, {employer}: you are shortlisted for a remote job, salary Tk {big}/month."], True),
        ("double", ["Double your money in 7 days.", "Invest Tk {amt} and get Tk {big} in 2 days, guaranteed.", "বিনিয়োগ করুন {amt} টাকা, ৭ দিনে দ্বিগুণ।",
                    "Taka invest korle 3 din e double."], False),
        ("crypto", ["Crypto signals group - 300% weekly profit guaranteed.", "Bitcoin trading e protidin {pct}% profit.", "USDT investment plan: daily {pct}% return."], False),
        ("abroad", ["Abroad job in Malaysia, 100% guaranteed visa.", "Dubai te chakri, beton 80,000 taka.", "Europe work permit available, salary 2 lakh."], False),
        ("course", ["Freelancing course: earn $500/month from home guaranteed.", "Digital marketing course korle mashe 50 hajar income guarantee."], False),
    ],
}

# requests per hook group and kind. kind decides action / techniques
GENERIC = {
    "cred": ["Send your PIN and OTP to verify.", "PIN ta bolen.", "6 digit code ta ei number e reply korun.", "Apnar OTP ta share korun.",
             "Send your NID number and date of birth.", "Tell us your card number, expiry and CVV.", "এখনই আপনার পিন নম্বর পাঠান।",
             "Read out the code that was just sent to you.", "Share the OTP you just received.", "Verification code ta amake bolen.",
             "NID er front back photo ar OTP pathan.", "আপনার ওটিপি কোডটি বলুন।", "Reply with the 6-digit code we sent.", "OTP ta bolen please."],
    "cred_link": ["Enter your PIN at {scamlink}", "Verify your account here: {scamlink} (enter PIN and OTP)", "Login korte ei link e PIN din: {scamlink}",
                  "Update your card details at {scamlink}", "এই লিংকে গিয়ে পিন দিন: {scamlink}"],
    "cred_dial": ["Wallet e add korte {dial} dial kore PIN din.", "Dial {dial} and enter your PIN to receive it."],
    "contact": ["Call {phone} now.", "Call korun {phone} ekhoni.", "Contact our agent at {phone}.", "Inbox korun details er jonno.",
                "এই নম্বরে যোগাযোগ করুন: {phone}", "Reply YES and our officer will call you."],
}
REQUESTS = {
    "account": {"cred": [], "cred_link": [], "cred_dial": [],
                "install": ["Install {app} so we can fix your account.", "Download {app} and share the code on screen.", "Account thik korte {app} install korun."],
                "contact": ["Call {phone} immediately to unblock.", "Ekhoni {phone} e call korun.", "Contact {hotline}0 for activation."]},
    "mistaken": {"pay": ["Ferot din {phone} e please.", "Taka ta ferot din na hole amar job jabe.", "Please ferot den {phone} e.", "দয়া করে টাকাটা ফেরত দিন।",
                         "Please send it back to {phone}.", "Cash out kore amake pathan please."],
                 "cred": ["Cancel korte apnar PIN ta bolen.", "Transfer cancel korte OTP ta bolen.", "Vul transfer cancel korte apnar PIN ta bolen."]},
    "relative": {"cred": ["Tomar PIN ta dao ami ektu send kore nei.", "Please send me the OTP that just came to your number.", "Ekta code jabe, oita amake bolo.",
                          "OTP ta pathao taratari."]},
    "prize": {"pay": ["Pay Tk {fee} processing fee to claim.", "Claim korte {fee} taka processing fee din.", "Just pay Tk {fee} delivery charge.",
                      "Tk {fee} {mfs} korun {phone} number e, prize pathiye dibo.", "পুরস্কার পেতে {fee} টাকা ফি দিন।", "Send Tk {fee} tax to receive it."],
              "link": ["Claim korte link e click korun: {scamlink}", "Tap {scamlink} now.", "Click to claim: {scamlink}", "পেতে নিচের লিংকে ক্লিক করুন: {scamlink}",
                       "Collect it here: {scamlink}"],
              "install": ["Download the spin app: {scamlink}/app.apk", "Install our reward app to claim.", "Join our {group} group to receive it."],
              "contact": ["Jitar jonno {phone} e WhatsApp korun.", "Reply YES to receive it.", "Call {phone} to claim.", "পুরস্কার পেতে {phone} নম্বরে কল করুন।"],
              "details": ["Reply with your name and address to receive it.", "Apnar nam, thikana ar {mfs} number pathan.", "Send your full name and address."],
              "cred": ["Claim korte apnar {mfs} OTP ta share korun.", "To receive, send the OTP you got.", "PIN diye confirm korun."],
              "cred_dial": []},
    "gift_parcel": {"pay": ["Pay Tk {fee} customs to release it.", "Customs fee {fee} taka {mfs} e pathan.", "Send Tk {fee} clearance charge to {phone}."],
                    "link": ["Release it here: {scamlink}"], "cred": ["Share the OTP you just received to release it."]},
    "parcel": {"pay": ["Pay Tk {fee} storage fee via {mfs}.", "Pay Tk {fee} duty via {mfs} to release.", "Delivery fee {fee} taka {mfs} korun {phone} e.",
                       "ডেলিভারি চার্জ {fee} টাকা পরিশোধ করুন।", "Pay Tk {fee} customs today or it will be returned."],
               "pay_link": ["Pay Tk {fee} here: {scamlink}", "Delivery fee dite link e jan: {scamlink}", "ডেলিভারি চার্জ {fee} টাকা পরিশোধ করতে লিংকে ক্লিক করুন: {scamlink}",
                            "Pay the duty at {scamlink}"],
               "link": ["Confirm address at {scamlink}", "Update address here {scamlink}", "Track and reschedule: {scamlink}", "ঠিকানা নিশ্চিত করুন: {scamlink}",
                        "Click {scamlink} within {hours}h."],
               "contact": ["Call korun {phone} ekhoni.", "Call {phone} to reschedule.", "Reply with a suitable time.", "এই নম্বরে কল করুন: {phone}"],
               "cred": ["Rider ke OTP ta bolen deliver korte.", "Share the code sent to you to confirm delivery.", "Delivery confirm korte {mfs} PIN din."]},
    "job": {"install": ["{group} e join korun.", "Join Telegram: hxxps://t[.]me/{tg}", "আজই {group}-এ যোগ দিন।", "Complete 5 tasks, get Tk {amt}.",
                        "Group e join kore task shuru korun.", "Join VIP: hxxps://t[.]me/{tg}", "Download our earning app and start."],
            "pay": ["Registration fee {fee} taka din.", "You need to deposit Tk {fee} as security first.", "রেজিস্ট্রেশন ফি {fee} টাকা দিন।",
                    "{fee} taka deposit diye task unlock korun.", "Pay Tk {fee} training fee to confirm.", "Invest korte {mfs} {phone}.", "Enroll now with Tk {fee}."],
            "contact": ["Call {phone}", "Details er jonno {phone} e WhatsApp korun.", "Inbox korun.", "Interested? Reply YES."],
            "link": ["Register: {scamlink}", "Apply here: {scamlink}"],
            "cred": ["Account khulte apnar OTP ta pathan.", "Verification er jonno NID ar OTP din."]},
}
ACTION = {"cred": 1, "cred_link": 1, "cred_dial": 1, "details": 1, "pay": 2, "pay_link": 2, "link": 3, "install": 4, "contact": 5}
TECH_BY_REQUEST = {"cred": {"T2"}, "cred_link": {"T2"}, "cred_dial": {"T2"}, "pay": {"T3"}, "pay_link": {"T3"}}

PRESSURE = {
    "account": ["Otherwise your account will be suspended.", "Na hole SIM off hoye jabe.", "This is your last warning.", "Do not tell anyone about this.",
                "Aj rater moddhe na korle account band hobe.", "Failure to respond will result in permanent closure.", "অন্যথায় আপনার অ্যাকাউন্ট বন্ধ হয়ে যাবে।",
                "Within {hours} hours or your wallet will be blocked.", "Legal action will be taken.", "Block theke bachte ekhoni korun."],
    "mistaken": ["Ami onek bipode.", "Please, amar job jabe.", "Ekhoni korun, somoy nai.", "Allah er dohai lage."],
    "relative": ["Khub urgent, kauke bolo na.", "Ami onek bipode, please taratari.", "Ekhoni lagbe, pore bujhiye bolbo."],
    "prize": ["Offer expires in 1 hour.", "Claim within 24 hours or it will be cancelled.", "Only {mins} minutes left!", "Ajker moddhe claim na korle batil.",
              "শুধুমাত্র আজকের জন্য।", "Hurry, limited winners!"],
    "parcel": ["Parcel will be returned in {hours} hours.", "Otherwise it will be destroyed.", "Within {hours}h or it will be returned.",
               "আজকের মধ্যে না করলে পার্সেল ফেরত যাবে।", "Last chance today."],
    "job": ["100% guaranteed.", "Hurry, limited seats!", "Offer closes tonight.", "Only 10 slots left.", "Trusted by 10,000 members.", "Aj e shesh shujog."],
}

# which requests are plausible for which hook group, with weights
REQUEST_MIX = {
    "account": [("cred", 6), ("cred_link", 3), ("cred_dial", 1), ("install", 0.6), ("contact", 0.5)],
    "mistaken": [("pay", 5), ("cred", 3)],
    "relative": [("cred", 1)],
    "prize": [("pay", 4), ("link", 4), ("install", 1.5), ("contact", 1.5), ("details", 1), ("cred", 1.5), ("cred_dial", 0.5)],
    "gift_parcel": [("pay", 6), ("link", 1), ("cred", 1)],
    "parcel": [("pay", 4), ("pay_link", 3), ("link", 4), ("contact", 1.5), ("cred", 1)],
    "job": [("install", 4), ("pay", 4), ("contact", 1.5), ("link", 1), ("cred", 0.6)],
}
HOOK_CLASS = {"account": 1, "mistaken": 1, "relative": 1, "prize": 2, "parcel": 4, "job": 3}
HOOK_TECH = {"prize": {"T4"}, "job": {"T6"}}
URGENT = re.compile(r"(?i)within \d|\b\d+ ?(hour|hours|ghonta|minute|min)\b|ekhoni|immediately|urgent|last (warning|chance)|expire|today only|"
                    r"suspend|block|band hobe|off hoye|bipode|taratari|hurry|limited|returned|cancel+ed|tonight|"
                    r"এখনই|জরুরি|বন্ধ হয়ে|আজকের মধ্যে|ঘণ্টার|অন্যথায়")
ORG_SLOT = re.compile(r"\{(mfs|bank|telco|courier|shop|employer|gov|org)\}")
ROLE_WORDS = re.compile(r"(?i)customs|courier notice|customer care|customer service|head office|\bHR\b|helpline|security")


def weighted(rng, pairs):
    items, weights = zip(*pairs)
    return rng.choices(items, weights=weights)[0]


def fraud_record(rng, group=None):
    group = group or weighted(rng, [("account", 4), ("mistaken", 1.5), ("relative", 0.8), ("prize", 3), ("parcel", 3), ("job", 3.5)])
    family, hooks, claims_org = rng.choice(HOOKS[group])
    kind = "gift_parcel" if family == "gift_parcel" else group
    req = weighted(rng, REQUEST_MIX[kind])
    options = REQUESTS[kind].get(req) or GENERIC[req]
    slots = Slots(rng, tg="".join(rng.choice(string.ascii_lowercase) for _ in range(5)) + "_bd")
    template = rng.choice(hooks)
    hook = fill(rng, template, slots)
    request = fill(rng, rng.choice(options), slots)
    p_rate = 0.6 if group in ("account", "relative", "mistaken") else 0.4
    pressure = fill(rng, rng.choice(PRESSURE[group]), slots) if rng.random() < p_rate else ""

    # priority order: credential requests make it class 1, otherwise the hook decides
    label = 1 if req in ("cred", "cred_link", "cred_dial") else HOOK_CLASS[group]
    tech = set(TECH_BY_REQUEST.get(req, ())) | HOOK_TECH.get(group, set()) | globals().get("HOOK_TECH_FAMILY", {}).get(family, set())
    if claims_org and ((ORG_SLOT.search(template) and (group != "mistaken" or "agent" in template)) or ROLE_WORDS.search(template)):
        tech.add("T1")
    if pressure or group in ("relative", "mistaken"):
        tech.add("T5")
    if family in ("double", "crypto", "abroad", "course") and req == "pay":
        tech.add("T3")
    if group == "prize" and req == "link" and "T1" not in tech:
        tech.add("T5")
    parts = [hook, request, pressure] if rng.random() < 0.7 else [hook, pressure, request]
    return dict(parts=parts, label=label, tech=tech, action=ACTION[req], family=f"{group}:{family}:{req}", fraud=True)


# --------------------------------------------------------------------------------------------------------------------
# Legitimate (0) and promotional (5) families
# --------------------------------------------------------------------------------------------------------------------
LEGIT = {
    "mfs_txn": ["Apnar cash-out {amt} taka successful. Balance {amt2} taka. TrxID {trx}", "{mfs}: You have received Tk {amt}.00 from {phone}. Fee Tk 0.00. Balance Tk {amt2}.00. TrxID {trx}",
                "{mfs}: Tk {amt} sent to {phone} successful. Fee Tk 5. Balance Tk {amt2}. TrxID {trx}", "আপনার {amt} টাকা ক্যাশ আউট সফল হয়েছে। বর্তমান ব্যালেন্স {amt2} টাকা।",
                "{mfs}: Payment of Tk {amt} to {shop} successful. TrxID {trx}", "Dhonyobad! Apnar Tk {amt} recharge successful. Balance Tk {amt2}.",
                "{mfs}: Cash In Tk {amt} successful. Balance Tk {amt2}. TrxID {trx}", "আপনি {phone} থেকে {amt} টাকা পেয়েছেন। ট্রানজেকশন আইডি {trx}।"],
    "otp": ["Your OTP is {otp}. Do not share it with anyone.", "{mfs} OTP: {otp}. Eta kauke bolben na. Meyad {mins} minute.",
            "{bank} OTP {otp} for Tk {amt} payment to {shop}. Never share this OTP with anyone.", "{otp} is your {shop} login code. Do not share this code.",
            "আপনার ওটিপি {otp}। এটি কাউকে দেবেন না।", "{mfs} verification code {otp}. {mfs} never asks for your code.",
            "Use {otp} to verify your {telco} account. Valid for {mins} minutes. Do not share.", "{bank}: {otp} is your one-time password. Bank staff will never ask for it."],
    "bank": ["{bank}: BDT {amt} debited from A/C {acc} at {shop} {area}. Avl bal BDT {amt2}.", "{bank}: BDT {big} credited to A/C {acc}. Salary for Nov.",
             "{bank}: Your card ending {acc} was used for BDT {amt} at {shop}.", "{bank}: Your e-statement for October is ready. View in the app."],
    "bill": ["Reminder: Your {telco} bill of Tk {amt} is due on {date}. Pay via the app.", "Your electricity bill for Oct is Tk {amt}. Due {date}. View/pay: {goodlink}",
             "{util}: Your payment of Tk {amt} was successful. Receipt no. {code}.", "{util}: Prepaid recharge Tk {amt} successful. Token {otp}{otp}.",
             "{util} gas bill Tk {amt} paid. Thank you.", "আপনার বিদ্যুৎ বিল {amt} টাকা, শেষ তারিখ {date}।"],
    "delivery": ["Your {shop} order {oid} has been shipped and will arrive by {date}. Track: {goodlink}", "Your order {oid} is out for delivery today.",
                 "{courier}: Parcel {pid} arrived at {city} hub. Collect from branch with this SMS and a photo ID.", "{courier}: Apnar parcel {pid} ajke deliver hobe. Rider: {name}.",
                 "{shop}: Your order {oid} was delivered. Thank you for shopping.", "Pathao: Your rider {name} is arriving in {mins} min. Share your trip PIN only with the rider.",
                 "আপনার অর্ডার {oid} আজ ডেলিভারি হবে।", "{courier}: Parcel {pid} will be delivered between {time} and 6 PM. Cash on delivery Tk {amt}."],
    "security": ["Security alert: new device logged in to your account. If this was you, ignore. If not, call {hotline}. We never ask for your PIN or OTP.",
                 "{mfs}: Never share your PIN or OTP with anyone, including our staff.", "{bank}: Beware of fraud calls. Bank never asks for card PIN or OTP.",
                 "{mfs}: Your PIN was changed successfully. If you did not do this, call {hotline}."],
    "telco": ["Dear customer, your {telco} {gb}GB pack expires on {date}. Dial {dial} to renew.", "{telco}: Your balance is Tk {amt2}. Valid till {date}.",
              "{telco}: Recharge of Tk {amt} successful.", "{telco}: Apnar internet pack er meyad {date} e shesh hobe."],
    "service": ["NSU Library: The book you reserved is available. Please collect within 2 days.", "Your passport is ready for collection at {city} office.",
                "Hi, this is {name} from the dentist's office. Your appointment is tomorrow at {time}. Reply C to confirm or call to reschedule.",
                "Interview schedule: Tuesday 10 AM, {area} office. Bring CV and NID copy. Reply YES to confirm. - HR, {employer}",
                "Your Pathao Food refund of Tk {amt} has been credited to your {mfs} account.", "{gov}: Your application {code} has been received.",
                "Boss: Meeting moved to {time}. Please join the Google Meet link in the calendar invite.", "Class kal 9 tar bodole 10 tay hobe. Sir mail koreche.",
                "{employer} HR: Your salary for November has been disbursed.", "Your NID correction request {code} is approved."],
    "personal": ["Bhai kal exam er routine ta pathaiso?", "Mama, ajke raate bari asbo. Bazar theke kichu lagbe?", "Ami ekhon {mfs} e {amt} taka pathaisi, dekh to ashche kina.",
                 "Kal {area} te dekha korbi?", "Ammu, ami {time} e baire aschi.", "Tor charger ta amar kache.", "আজ রাতে খাওয়ার দাওয়াত, চলে আসিস।",
                 "Assignment ta submit koreso?", "Happy birthday {name}! 🎂", "Bazar korte jabo, ki ki lagbe bolo.", "Bhai kal match dekhbi?"],
    "warning": ["Sabdhan! Ekta SMS ashche je 'apnar {mfs} PIN din'. Eta scam. Keu PIN chaile dibi na.",
                "FYI: got a text saying I won Tk {big}, asked for a fee. Obviously fake, ignore such messages.",
                "Ammu, keu phone kore {mfs} er OTP chaile dibe na, eta protarona.", "সাবধান! কেউ পিন বা ওটিপি চাইলে দেবেন না। এটি প্রতারণা।",
                "Police alert: fake 'parcel held' messages are circulating. Never pay via unknown links.",
                "Dost, ekta message aslo 'parcel atke ase, fee pay koro'. Scam mone hoy, report korlam."],
}
PROMO = ["Eid offer! Sob item e {pct}% discount.", "Get {pct}% cashback on your next top-up with code EID{pct}.", "{shop} 11.11 sale starts tonight 12 AM. Vouchers up to Tk {amt}.",
         "Learn English in 30 days! Admission going on. Call now.", "Install our app and get Tk {fee} off your first order. Code: WELCOME{fee}",
         "{telco} Mega Offer! Buy 1GB get 1GB free. Dial {dial}", "ঈদ উপলক্ষে সব পণ্যে {pct}% ছাড়! আজই কিনুন।", "Pizza combo: 2 large pizzas + drink for Tk {amt} today only!",
         "Book your dream apartment in {area}, easy installment. Call {phone}", "{shop}: End of season sale up to {pct}% off. Visit your nearest outlet. T&C apply",
         "{telco}: Special offer! {gb}GB for Tk {fee}, 7 days. Dial {dial}", "{bank}: 0% EMI for 12 months on all purchases at {shop}.",
         "{shop}: 1 ta kinle 1 ta free! Offer cholbe {date} porjonto.", "Sir, hair fall problem? Our herbal oil is very popular. {pct}% discount today only, order now",
         "{shop} theke shop korun, delivery free! {goodlink}", "IELTS coaching: new batch starts {date}. Seat limited. Call {phone}",
         "{mfs} e payment korle {pct}% cashback, {shop} e. T&C apply.", "New collection arrived at {shop}! Visit {goodlink}", "Gym membership {pct}% off this month. Call {phone}",
         "{shop}: Order 3 times this week and unlock a Tk {fee} voucher.", "আমাদের নতুন শাখা {area}-তে চালু হয়েছে। উদ্বোধনী অফারে {pct}% ছাড়।"]
NOISE_CHARS = "bcdfghjklmnpqrstvwxzaeiouy"


def gibberish(rng, lo=4, hi=14):
    return "".join(rng.choice(NOISE_CHARS) for _ in range(rng.randint(lo, hi)))


def legit_record(rng):
    family = weighted(rng, [("mfs_txn", 3), ("otp", 3), ("bank", 1.5), ("bill", 1.5), ("delivery", 2.5), ("security", 1.5),
                            ("telco", 1), ("service", 2), ("personal", 2), ("warning", 1.5), ("noise", 0.5)])
    if family == "noise":
        text = " ".join(gibberish(rng) for _ in range(rng.randint(1, 3)))
        return dict(parts=[text], label=0, tech=set(), action=0, family="legit:noise", fraud=False, raw=True)
    slots = Slots(rng)
    return dict(parts=[fill(rng, rng.choice(LEGIT[family]), slots)], label=0, tech=set(), action=0, family=f"legit:{family}", fraud=False)


def promo_record(rng):
    slots = Slots(rng)
    return dict(parts=[fill(rng, rng.choice(PROMO), slots)], label=5, tech=set(), action=0, family="promo", fraud=False)


# --------------------------------------------------------------------------------------------------------------------
# Formats: plain, conversation, call transcript, group chat, email, notice
# --------------------------------------------------------------------------------------------------------------------
OPENERS = [("Hello", "Hi, who is this?"), ("Assalamu alaikum", "Walaikum assalam, ke bolchen?"), ("Apu, ekta kotha chilo", "bolen"),
           ("Good morning sir", "Good morning, who's this?"), ("Hi, I got your number from a friend", "Which friend?"),
           ("Brother, ekta help lagbe", "ki help?"), ("Sir, apni ki {mfs} use koren?", "ha, keno?"), ("Bhaiya, kemon achen?", "valo, apni ke?")]
FILLERS = ["ki?", "hmm", "ok", "accha", "ji bolen", "I see", "right", "what?", "ki hoyeche?", "kothay?", "ami to pai nai", "sure?", "ok, tarpor?"]
ENDINGS = ["ami ekhon busy", "dekhchi", "eta scam naki?", "ok wait", "I will check", "keno?", ""]
LEGIT_CHATS = [
    ["bhai, {amt} taka ferot dibi kobe?", "sunday dibo, {mfs} e pathaya dibo", "ok thik ase"],
    ["Is my order here?", "Rider called, will deliver at {time}", "ok I'll pay cash on delivery"],
    ["I forgot my {mfs} PIN. How can I reset it?", "Dial {dial} and choose Reset PIN. Never share your PIN with anyone, including our staff.", "Thank you"],
    ["kal class ase?", "ha 10 tay", "ok thanks"], ["parcel ta ki pela?", "ha, ajke delivery dilo", "great"],
    ["Ma, {mfs} e {amt} taka pathalam", "peyechi, dhonnobad baba", "khawa dawa koro thik moto"],
    ["OTP ashche ekta, ami to kichu kori nai", "kauke bolbi na, ignore kor", "accha"],
    ["Sir, my card got blocked at ATM", "Please visit the nearest {bank} branch with your NID. Do not share your PIN with anyone.", "ok"],
    ["Hello, {courier} theke bolchi, apnar parcel ajke {time} e dibo", "thik ache, basay thakbo", "dhonnobad"],
    ["Did you get the invoice?", "yes, paid via {bank}", "thanks, received"],
]
PROMO_CHATS = [["Sir, hair fall problem?", "Our herbal oil is very popular", "{pct}% discount today only, order now"],
               ["Apu, notun collection ashche", "{pct}% off cholche", "Page e inbox korun"]]
MARKERS = [("S", "R"), ("A", "B"), ("[Sender]", "[You]"), ("Caller", "You"), ("s", "r"), ("[sender]", "[you]"), (None, None)]
EMAIL_OPEN = ["Dear Valued Customer,", "Dear Sir/Madam,", "Dear User,", "Dear Customer,", "Hello,", "Respected customer,"]
EMAIL_FILL = ["As part of our regular communication, please read the following.", "We are writing to inform you about your account.",
              "Thank you for staying with us.", "Please read this notice carefully.", "This is an automated message."]
EMAIL_CLOSE = ["Regards, {org} Team", "Sincerely, Support Team", "Thank you. Customer Service", "Best regards, {org}", "- {org} Security"]
GROUP_NAMES = ["Nusrat", "Rahim", "David", "Lisa", "James", "Ahmed", "Michael", "Tania", "Rafi"]
GROUP_CHAT = ["bhai kal match dekhbi?", "exam kobe?", "Friday at 5", "ok done", "kal ke ashbe?", "haha", "assignment ta keu pathao", "👍"]


def render(rng, rec):
    """Turn record parts into a final text in one of several registers."""
    parts = [p for p in rec["parts"] if p]
    if rec.get("raw"):
        return parts[0], "plain"
    fmt = weighted(rng, [("plain", 52), ("conv", 20), ("call", 7), ("group", 7), ("email", 9), ("notice", 5)])
    slots = Slots(rng)
    if fmt == "plain":
        return " ".join(parts), fmt
    if fmt == "notice":
        return f"{rng.choice(['Notice', 'Reminder', 'Alert', 'Important', 'Update'])}: " + " ".join(parts), fmt
    if fmt == "email":
        org = slots["org"]
        subject = rng.choice([f"Your {org} update", f"Message from {org}", f"Important: account notice", f"{org} notification"])
        body = [rng.choice(EMAIL_OPEN)] + ([rng.choice(EMAIL_FILL)] if rng.random() < 0.5 else []) + parts + [fill(rng, rng.choice(EMAIL_CLOSE), slots)]
        return f"{rng.choice(['Subject', 'subject', 'SUBJECT'])}: {subject}. " + " ".join(body), fmt
    if fmt == "group":
        chatter = [f"[Group] {rng.choice(GROUP_NAMES)}: {rng.choice(GROUP_CHAT)}" for _ in range(rng.randint(1, 3))]
        return " ||| ".join(chatter + [f"[Group] +8801XXXXXXXXX: {' '.join(parts)}"]), fmt

    s, r = ("Caller", "You") if fmt == "call" else rng.choice(MARKERS)
    if rec["label"] == 0 and rng.random() < 0.6:
        turns = [(i % 2, fill(rng, t, slots)) for i, t in enumerate(rng.choice(LEGIT_CHATS))]
    elif rec["label"] == 5 and rng.random() < 0.5:
        turns = [(0, fill(rng, t, slots)) for t in rng.choice(PROMO_CHATS)]
    else:
        turns = []
        if rec["fraud"]:
            for _ in range(rng.choice([0, 1, 1, 2, 3, 4])):
                a, b = rng.choice(OPENERS)
                turns += [(0, fill(rng, a, slots)), (1, fill(rng, b, slots))]
        for i, p in enumerate(parts):
            turns.append((0, p))
            if i < len(parts) - 1 and rng.random() < 0.7:
                turns.append((1, rng.choice(FILLERS)))
        if rec["fraud"] and rng.random() < 0.4:
            turns.append((1, rng.choice(ENDINGS) or "ok"))
    turns = turns[:12]
    if s is None:
        return " ||| ".join(t for _, t in turns), fmt
    sep = " " if s.startswith("[") else ""
    return " ||| ".join(f"{(s, r)[who]}:{sep if sep else ' '}{t}" for who, t in turns), fmt


# --------------------------------------------------------------------------------------------------------------------
# Corruption engine (the adversarial noise listed in the problem statement)
# --------------------------------------------------------------------------------------------------------------------
HOMO = {"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "x": "х", "y": "у", "i": "і", "A": "А", "E": "Е", "O": "О",
        "P": "Р", "C": "С", "B": "В", "H": "Н", "K": "К", "M": "М", "T": "Т"}
LEET = {"o": "0", "i": "1", "l": "1", "e": "3", "a": "@", "s": "$"}
ZW = ["​", "‌", "‍", "⁠"]
EMOJI = ["💰", "🎁", "🔥", "⚠️", "📲", "😊", "✅", "❗", "🎉", "👉", "💸", "📦"]


def corrupt(rng, text, strength=None):
    strength = strength or rng.choice([1, 1, 2, 2, 3])
    ops = rng.sample(["homo", "zw", "char", "space", "case", "emoji", "noise", "leet", "repeat"], k=min(strength + 1, 9))
    chars = list(text)
    for op in ops:
        if op == "homo":
            chars = [HOMO[c] if c in HOMO and rng.random() < 0.15 else c for c in chars]
        elif op == "leet":
            chars = [LEET[c] if c in LEET and rng.random() < 0.06 else c for c in chars]
        elif op == "zw":
            for _ in range(rng.randint(1, 4)):
                chars.insert(rng.randrange(len(chars) + 1), rng.choice(ZW))
        elif op == "char":
            for _ in range(rng.randint(1, max(2, len(chars) // 25))):
                i = rng.randrange(len(chars))
                if not chars[i].isalpha():
                    continue
                k = rng.random()
                if k < 0.35:
                    del chars[i]
                elif k < 0.65 and i + 1 < len(chars):
                    chars[i], chars[i + 1] = chars[i + 1], chars[i]
                else:
                    chars.insert(i, rng.choice(string.ascii_lowercase))
        elif op == "repeat":
            for _ in range(rng.randint(1, 3)):
                i = rng.randrange(len(chars))
                if chars[i].isalpha():
                    chars[i:i + 1] = [chars[i]] * rng.randint(2, 4)
        elif op == "space":
            s = "".join(chars)
            words = s.split(" ")
            out = []
            for w in words:
                out.append(w)
                r = rng.random()
                out.append("" if r < 0.12 else "  " if r < 0.17 else " ")
            chars = list("".join(out).rstrip())
        elif op == "case":
            s = "".join(chars)
            mode = rng.random()
            s = s.upper() if mode < 0.3 else s.lower() if mode < 0.5 else "".join(c.upper() if rng.random() < 0.2 else c for c in s)
            chars = list(s)
        elif op == "emoji":
            for _ in range(rng.randint(1, 3)):
                chars.insert(rng.randrange(len(chars) + 1), " " + rng.choice(EMOJI) + " ")
        elif op == "noise":
            words = "".join(chars).split(" ")
            for _ in range(rng.randint(1, 2)):
                words.insert(rng.randrange(len(words) + 1), gibberish(rng, 5, 11))
            chars = list(" ".join(words))
    return "".join(chars)


def bangla_zwnj(rng, text):
    """Bangla text often carries stray ZWNJ between letters."""
    chars = list(text)
    for i in range(len(chars) - 1, 0, -1):
        if "ঀ" <= chars[i] <= "৿" and rng.random() < 0.04:
            chars.insert(i, "‌")
    return "".join(chars)


def generate(n, seed=42, mix=(0.30, 0.17, 0.12, 0.14, 0.12, 0.15), corrupt_rate=0.35):
    """mix = share of (legit, account/MFS fraud, prize, job, parcel, promo) records."""
    rng = random.Random(seed)
    rows = []
    kinds = ["legit", "mfs", "prize", "job", "parcel", "promo"]
    for _ in range(n):
        kind = rng.choices(kinds, weights=mix)[0]
        if kind == "legit":
            rec = legit_record(rng)
        elif kind == "promo":
            rec = promo_record(rng)
        else:
            group = {"mfs": weighted(rng, [("account", 4), ("mistaken", 1.5), ("relative", 0.8)]), "prize": "prize", "job": "job", "parcel": "parcel"}[kind]
            rec = fraud_record(rng, group)
        text, fmt = render(rng, rec)
        if rec["fraud"] and URGENT.search(text):
            rec["tech"].add("T5")
        noisy = rng.random() < corrupt_rate and not rec.get("raw")
        if noisy:
            text = corrupt(rng, text)
        if any("ঀ" <= ch <= "৿" for ch in text) and rng.random() < 0.3:
            text = bangla_zwnj(rng, text)
        rows.append(dict(text=text, label=rec["label"], techniques="|".join(sorted(rec["tech"])) or "NONE", action=rec["action"],
                         family=rec["family"], fmt=fmt, noisy=noisy))
    return rows


# --------------------------------------------------------------------------------------------------------------------
# v2: wider coverage of stories, hard negatives and registers
# --------------------------------------------------------------------------------------------------------------------
HOOKS["account"] += [
    ("loan", ["{bank}: Your instant loan of Tk {big} is approved.", "Apnar nam e {big} taka loan approve hoyeche, {bank} theke bolchi.",
              "{bank} থেকে আপনার {big} টাকার ঋণ অনুমোদিত হয়েছে।"], True),
    ("upgrade", ["{telco}: Free 5G SIM upgrade is available for your number.", "{telco} theke bolchi, apnar SIM 4G/5G te upgrade korte hobe.",
                 "{mfs} app er notun version e account shift korte hobe."], True),
    ("hacked", ["Your {shop} account was hacked, we are securing it.", "Apnar Facebook account hack hoyeche, ami support theke bolchi.",
                "We noticed someone is using your {mfs} account from another district."], True),
    ("police", ["{gov}: A case has been filed against your NID.", "Ami thana theke bolchi, apnar nam e ekta complaint esheche.",
                "Cyber crime unit: your number is linked to fraud."], True),
    ("reward_points", ["{bank}: Your {big} reward points will expire today.", "{shop} wallet e Tk {amt} balance ache, use korte verify korun."], True),
]
HOOKS["prize"] += [
    ("survey", ["Complete a 1-minute survey from {shop} and win {prize}.", "{telco} customer survey: answer 3 questions, get Tk {amt} bonus."], True),
    ("selected", ["Dear customer, you are the lucky {amt}th visitor!", "Your number was randomly selected as today's winner.",
                  "আপনার নম্বরটি আজকের বিজয়ী হিসেবে নির্বাচিত হয়েছে।"], False),
    ("tv_show", ["Congratulations from the TV quiz show! You won {prize}.", "Radio contest e apni {big} taka jitechen."], False),
]
HOOKS["parcel"] += [
    ("cod_refund", ["{courier}: Your COD amount Tk {amt} was charged twice.", "Apnar parcel er payment fail hoyeche, abar korte hobe."], True),
    ("unknown", ["You have a parcel waiting that you did not order.", "Apnar nam e ekta unknown parcel esheche {city} theke.",
                 "আপনার নামে একটি পার্সেল এসেছে।"], False),
    ("reschedule", ["{courier}: Delivery rescheduled. Small redelivery fee applies.", "Second delivery attempt requires a fee."], True),
]
HOOKS["job"] += [
    ("loan_fee", ["Instant loan Tk {big} without documents!", "Bina jamanote {big} taka loan, 10 minute e approval."], False),
    ("mlm", ["Join our business, add 3 members and earn Tk {big} monthly.", "Network marketing e join kore mashe lakh taka income."], False),
    ("tutor", ["Online tutor needed, Tk {big}/month, no experience.", "Typing job: protidin 2 ghonta kaj, Tk {amt} income."], False),
    ("forex", ["Forex trading account: guaranteed {pct}% monthly profit.", "Gold investment plan, mashe {pct}% munafa nishchit."], False),
]
REQUESTS["account"]["install"] += ["Play Store theke {app} namiye code ta bolen."]
REQUESTS["job"]["pay"] += ["Loan processing fee Tk {fee} age pathan.", "Membership fee Tk {fee} {mfs} korun."]

LEGIT["mfs_txn"] += ["{mfs}: Bill payment of Tk {amt} to {util} successful. TrxID {trx}", "{mfs}: You received Tk {amt} cashback for your payment at {shop}.",
                     "Merchant payment Tk {amt} received from {phone}. TrxID {trx}", "{mfs}: Add Money Tk {amt} from {bank} successful."]
LEGIT["delivery"] += ["{courier}: Your parcel {pid} has been picked up from the seller.", "{shop}: Your order {oid} is confirmed. Expected delivery {date}.",
                      "Foodpanda: Your rider {name} has picked up your order.", "{courier}: Parcel {pid} returned to seller as requested.",
                      "{courier}: Apnar parcel {pid} {area} branch e pouche geche. Office time e collect korun.", "Your DHL shipment {pid} cleared customs and is out for delivery."]
LEGIT["bill"] += ["{util}: Your bill of Tk {amt} is overdue. Please pay by {date} to avoid disconnection.", "{telco}: Your postpaid bill Tk {amt} is due tomorrow.",
                  "{util}: Scheduled power outage in {area} on {date}, 9 AM to 2 PM.", "WASA: Water supply will be off in {area} tomorrow for maintenance."]
LEGIT["security"] += ["{bank}: Your card will be locked after 3 wrong PIN attempts. Call {hotline} for help.",
                      "{mfs}: Your account is temporarily locked due to wrong PIN attempts. Visit a customer care center with NID.",
                      "{mfs}: We will never call you for OTP. Report suspicious calls to {hotline}.", "{bank}: Your password expires in 5 days. Change it in the app."]
LEGIT["service"] += ["{employer}: Your application has been received. Shortlisted candidates will be called for interview. No fee is charged.",
                     "Your Bdjobs profile was viewed by {employer}.", "{gov}: Vaccination camp at {area} school on {date}.",
                     "Insurance premium Tk {amt} received. Policy {code} active.", "Exam result published. Check on the board website.",
                     "{shop}: Your refund of Tk {amt} has been processed to your card.", "Dear parent, school will remain closed on {date}.",
                     "Your Uber trip receipt: Tk {amt}. Thank you for riding.", "Doctor's serial confirmed for {date} at {time}. Serial {mins}."]
LEGIT["personal"] += ["Apu, {mfs} e {amt} taka pathiyecho? Bazar korbo.", "Bhai, kal tor {mfs} number ta pathaish, taka ferot dibo.",
                      "ami pouchaisi, tension nio na", "Office theke dekhi korbo, rasta jam", "Shobai ke Eid Mubarak!", "Ajke {time} e meeting, bhulben na.",
                      "Parcel ta ami receive korechi, thanks!", "Dadu hospital e, shondhay jabo dekhte.", "আম্মু, আমি ঠিক আছি, রাতে কল দিব।"]
PROMO += ["{telco}: Recharge Tk {fee} and get {gb}GB bonus. Hurry, today only!", "{shop} Mega Sale: up to {pct}% off, today only! Shop now: {goodlink}",
          "{shop}: Shop for Tk {amt} and get a chance to win {prize} in our raffle. T&C apply.", "Admission open: BBA, CSE at {city} University. Call {phone}",
          "{bank} credit card: {pct}% cashback on dining every Friday.", "Hotel booking {pct}% off for {mfs} users. Book now.", "Free home delivery on all medicines this week.",
          "নতুন অফার! {gb}জিবি ইন্টারনেট মাত্র {fee} টাকায়।", "{shop}: Flash sale at 8 PM! Limited stock.", "Buy 2 get 1 free on all shirts at {shop}.",
          "Get a free consultation at our skin clinic in {area}. Call {phone}", "{shop} app download korle first order e Tk {fee} discount."]


def warning_record(rng):
    """A message *about* a scam (quoting it) is legitimate."""
    inner = fraud_record(rng)
    quoted = " ".join(p for p in inner["parts"] if p)
    frame = rng.choice(["Sabdhan! Ei message ta ashche: \"{q}\" Eta scam, keu reply korben na.", "FYI ekta fake SMS ghurche: '{q}' Ignore korun.",
                        "Beware of messages like: {q} This is fraud. Report to {hotline}.", "Ma, eirokom message ashle kichu korben na: \"{q}\"",
                        "সাবধান! এই ধরনের মেসেজ প্রতারণা: \"{q}\"", "Got this today lol: \"{q}\" obviously a scam, blocked the number.",
                        "Police notice: fraudsters send texts like \"{q}\" Never share PIN/OTP or pay fees."])
    slots = Slots(rng)
    return dict(parts=[frame.replace("{q}", quoted).format_map(slots)], label=0, tech=set(), action=0, family="legit:warning_quote", fraud=False)


SUPPORT_CHATS = [
    ["Hello, my {mfs} transfer failed but money was deducted.", "Sorry for the trouble. It will be reversed within 24 hours. Please never share your PIN.", "ok thanks"],
    ["Amar parcel kobe ashbe?", "Sir, apnar order {oid} kal deliver hobe.", "accha"],
    ["Card ta lost hoye geche", "Please call {hotline} or use the app to block it immediately.", "done, thanks"],
    ["Ami OTP pacchi na", "Please check network and request again after {mins} minutes. Do not share the OTP with anyone.", "ok"],
    ["Bill ta ki pay hoyeche?", "Yes, Tk {amt} received on {date}. Receipt {code}.", "great"],
]
LEGIT_CHATS += SUPPORT_CHATS + [
    ["Bhai, {mfs} e {amt} taka pathaisi, peyecho?", "ha peyechi", "ok"], ["tor OTP ashche? ami login korte parchi na", "eta tor nijer phone e ashbe, ami dekhte parbo na", "accha"],
    ["Keu ki {mfs} er nam e call diye OTP chaise?", "ha, ami dei nai", "valo korecho, eta scam"],
]


def generate_v2(n, seed=42, corrupt_rate=0.35):
    rng = random.Random(seed)
    kinds = [("legit", 0.24), ("warn", 0.04), ("mfs", 0.18), ("prize", 0.12), ("job", 0.14), ("parcel", 0.12), ("promo", 0.16)]
    rows = []
    for _ in range(n):
        kind = weighted(rng, kinds)
        if kind == "legit":
            rec = legit_record(rng)
        elif kind == "warn":
            rec = warning_record(rng)
        elif kind == "promo":
            rec = promo_record(rng)
        else:
            group = {"mfs": weighted(rng, [("account", 4), ("mistaken", 1.5), ("relative", 0.8)])}.get(kind, kind)
            rec = fraud_record(rng, group)
        text, fmt = render(rng, rec)
        if rec["fraud"] and URGENT.search(text):
            rec["tech"].add("T5")
        noisy = rng.random() < corrupt_rate and not rec.get("raw")
        if noisy:
            text = corrupt(rng, text)
        if any("ঀ" <= ch <= "৿" for ch in text) and rng.random() < 0.3:
            text = bangla_zwnj(rng, text)
        rows.append(dict(text=text, label=rec["label"], techniques="|".join(sorted(rec["tech"])) or "NONE", action=rec["action"],
                         family=rec["family"], fmt=fmt, noisy=noisy))
    return rows


# --------------------------------------------------------------------------------------------------------------------
# v3: Bangla / Banglish coverage for every story and request, link-less link requests
# --------------------------------------------------------------------------------------------------------------------
GENERIC["cred"] += ["Reply with your current PIN and a new PIN.", "Apnar current PIN ar notun PIN reply korun.", "আপনার বর্তমান পিন ও নতুন পিন পাঠান।",
                    "Pin number ta din, ami thik kore dicchi.", "আপনার কার্ড নম্বর ও সিভিভি দিন।", "NID number ar jonmo tarikh pathan.",
                    "OTP ashle amake bolben.", "আপনার মোবাইলে যাওয়া কোডটি বলুন।", "Code ta reply din.", "Enter the code you got by SMS here."]
GENERIC["cred_link"] += ["লিংকে গিয়ে আপনার পিন দিয়ে ভেরিফাই করুন: {scamlink}", "Link e giye PIN ar OTP din: {scamlink}"]
REQUESTS["prize"]["link"] += ["Claim korte link e click korun.", "লিংকে ক্লিক করে পুরস্কার নিন।", "Link e click kore claim korun: {scamlink}",
                              "পেতে লিংকে ক্লিক করুন।", "Niche link e jan."]
REQUESTS["prize"]["pay"] += ["Prize nite {fee} taka delivery charge din.", "ডেলিভারি চার্জ {fee} টাকা বিকাশ করুন।", "Processing fee {fee} taka pathan {phone} e."]
REQUESTS["prize"]["contact"] += ["Details er jonno {phone} e call korun.", "পুরস্কার নিতে হোয়াটসঅ্যাপ করুন {phone}।"]
REQUESTS["parcel"]["pay_link"] += ["Delivery fee dite link e jan.", "Fee pay korte link e click korun.", "চার্জ দিতে লিংকে যান।",
                                   "Customs fee dite link e jan."]
REQUESTS["parcel"]["link"] += ["Address confirm korte link e click korun.", "ঠিকানা আপডেট করতে লিংকে ক্লিক করুন।", "Link e giye address din."]
REQUESTS["parcel"]["pay"] += ["Parcel chharate {fee} taka {mfs} korun.", "শুল্ক {fee} টাকা বিকাশে পাঠান।"]
REQUESTS["job"]["install"] += ["WhatsApp e join korun.", "Telegram group e join korun.", "হোয়াটসঅ্যাপে যোগ দিন।", "টেলিগ্রামে যোগ দিন।",
                               "Amader app download kore kaj shuru korun.", "Group e add hote reply din.", "প্রতিদিনের টাস্ক শেষ করুন।"]
REQUESTS["job"]["pay"] += ["Kaj shuru korte {fee} taka registration fee din.", "জামানত {fee} টাকা দিন।", "Invest korun {amt} taka, pabe {big}."]
REQUESTS["job"]["contact"] += ["বিস্তারিত জানতে কল করুন {phone}।", "Interested hole inbox korun."]
REQUESTS["account"]["contact"] += ["এখনই {phone} নম্বরে কল করুন।"]
REQUESTS["mistaken"]["pay"] += ["টাকাটা {phone} নম্বরে ফেরত পাঠান।", "Ferot pathan please, ami gorib manush."]

HOOKS["job"] += [
    ("wfh_bn", ["ঘরে বসে মাসে {big} টাকা আয়।", "মোবাইল দিয়ে প্রতিদিন {amt} টাকা ইনকাম করুন।", "Mobile diye ghore boshe income korun, din e {amt} taka.",
                "Chatro chatri der jonno part time kaj, mashe {big} taka.", "ছাত্রছাত্রীদের জন্য পার্ট টাইম কাজ, মাসে {big} টাকা।",
                "Ghore boshe protidin {amt} taka income.", "Sudhu mobile thakle protidin {amt} taka aay."], False),
    ("invest_bn", ["{amt} টাকা বিনিয়োগে মাসে {big} টাকা লাভ।", "Taka double er nishchit uppay!", "দৈনিক {pct}% লাভের গ্যারান্টি।"], False),
]
HOOKS["prize"] += [
    ("win_bn", ["অভিনন্দন! আপনি {prize} জিতেছেন।", "Apnar number lucky draw te {prize} jitche!", "আপনি {big} টাকার উপহার পেয়েছেন।",
                "Apni {amt} taka cashback jitechen!", "অভিনন্দন! আপনার নম্বরটি পুরস্কারের জন্য নির্বাচিত।"], False),
]
HOOKS["parcel"] += [
    ("held_bn", ["Parcel atke ase.", "Apnar parcel customs e atke ache.", "আপনার কুরিয়ার পার্সেল অফিসে আটকে আছে।", "Apnar order er parcel hold e ache.",
                 "আপনার নামে বিদেশ থেকে পার্সেল এসেছে।"], False),
]
HOOKS["account"] += [
    ("expiry_bn", ["Your {mfs} PIN will expire today.", "Apnar {mfs} account er meyad shesh hobe ajke.", "আপনার {mfs} অ্যাকাউন্ট আজ বন্ধ হয়ে যাবে।",
                   "{mfs} service bondho hoye jabe ajke."], True),
    ("bonus_bn", ["{mfs} বোনাস: আপনি {amt} টাকা বোনাস পেয়েছেন।", "Apnar {mfs} wallet e {amt} taka bonus jog hoyeche."], True),
]
REQUEST_MIX["account"] += [("cred_dial", 0.5)]
HOOK_TECH_FAMILY = {"bonus": {"T4"}, "bonus_bn": {"T4"}, "reward_points": {"T4"}}

LEGIT["mfs_txn"] += ["আপনার একাউন্টে {amt} টাকা জমা হয়েছে। ব্যালেন্স {amt2} টাকা।", "{mfs}: Apnar {amt} taka send money sofol hoyeche. TrxID {trx}",
                     "রিচার্জ সফল: {amt} টাকা। ধন্যবাদ।"]
LEGIT["otp"] += ["আপনার {mfs} ভেরিফিকেশন কোড {otp}। কাউকে বলবেন না।", "{otp} apnar login code. Kauke share korben na.", "OTP {otp}. Meyad {mins} minute. Kauke diben na."]
LEGIT["delivery"] += ["আপনার পার্সেল {pid} আজ ডেলিভারি হবে।", "Apnar order ti pathano hoyeche, {date} er moddhe pouchabe.", "{courier}: Rider apnar basar shamne, call dibe."]
LEGIT["personal"] += ["Ghore boshe porashona korchi, kal dekha hobe.", "Ajke office theke taratari ashbo.", "আজকে বাসায় ফিরতে দেরি হবে।",
                      "Kal job interview, dua koro.", "Bhai notun chakri peyechi, treat dibo!", "Salary ashle tor taka ferot dibo."]
PROMO += ["ঘরে বসে অর্ডার করুন, ফ্রি হোম ডেলিভারি!", "Notun shop khulche {area} te, opening offer {pct}% chhar.", "Online e order korun, cash on delivery.",
          "শীতের কালেকশনে {pct}% ছাড়। আজই আসুন।", "Freelancing course e admission cholche. Ashon shikhi.", "Daily {gb}GB pack mattro {fee} taka. Dial {dial}"]


# --------------------------------------------------------------------------------------------------------------------
# v4: scam types from smishing research (wrong-number, fake payment confirmation, overpayment, fake app, SIM swap,
# missed payment, pig-butchering) and their legitimate look-alikes
# --------------------------------------------------------------------------------------------------------------------
HOOKS["mistaken"] += [
    ("fake_confirm", ["{mfs}: You have received Tk {amt} from {phone}. TrxID {trx}. ||| Bhai, oi taka ta vul kore pathaisi.",
                      "Apnar {mfs} e Tk {amt} jog hoyeche. Ami vul number e pathiye felechi.", "আপনার অ্যাকাউন্টে {amt} টাকা এসেছে, ভুল করে পাঠিয়েছি।",
                      "Did you just get Tk {amt}? I sent it to the wrong number by mistake."], True),
    ("overpay", ["Apnake {amt} taka beshi pathiye felechi.", "I paid you Tk {big} instead of {amt} by mistake.", "অতিরিক্ত {amt} টাকা চলে গেছে আপনার কাছে।"], False),
]
REQUESTS["mistaken"]["pay"] += ["Baki ta ferot pathan please.", "Please return the extra to {phone}.", "বাকি টাকা ফেরত দিন {phone} নম্বরে।"]
HOOKS["account"] += [
    ("fake_app", ["{mfs}: Notun app update na korle account bondho hobe.", "Your {mfs} app is outdated.", "{bank} mobile app er notun version ashche.",
                  "আপনার {mfs} অ্যাপ আপডেট করতে হবে।"], True),
    ("sim_swap", ["{telco}: Your SIM replacement request is being processed.", "Apnar SIM replace hocche, confirm korte hobe.",
                  "{telco} theke bolchi, apnar SIM 5G te update korte hobe."], True),
    ("missed_payment", ["{util}: Your last bill payment failed.", "{telco}: Payment failed, your connection will be cut today.",
                        "Your card payment to {shop} was declined.", "{util}: বিল পরিশোধ ব্যর্থ হয়েছে।"], True),
    ("fake_care", ["Ami {mfs} customer care theke bolchi, apnar complaint ta niye.", "Hello, {bank} call center theke bolchi.",
                   "{mfs} হেল্পলাইন থেকে বলছি, আপনার অভিযোগটি দেখছি।"], True),
]
REQUESTS["account"]["install"] += ["Update korte {scamlink}/app.apk theke install korun.", "Install the new version from {scamlink}"]
HOOKS["job"] += [
    ("wrong_number", ["Hi, is this {name}? ||| No, wrong number ||| Sorry! Nice to meet you anyway, I trade crypto from {city}.",
                      "Sorry, wrong number. By the way, I make {pct}% daily on a trading app, want to learn?",
                      "Hello {name} apu? ||| na, ami na ||| oh sorry! Apni ki investment e interested? Mashe {big} taka profit."], False),
    ("hotel_review", ["Rate hotels on our app and earn Tk {fee} per rating.", "Google Map e review dile protita te {fee} taka."], False),
    ("captcha", ["Captcha typing job: Tk {amt} daily from your phone.", "Data entry kaj, protidin 2 ghonta, Tk {amt}."], False),
]
HOOKS["parcel"] += [
    ("rider_call", ["{courier} rider: Apnar address khuje pacchi na.", "Rider here, I can't find your house."], True),
    ("wrong_item", ["{courier}: A wrong item was sent to you, refund available.", "Apnar order er product bodle dite hobe, {courier} theke bolchi."], True),
]
HOOKS["prize"] += [
    ("giveaway", ["Facebook giveaway winner! You got {prize}.", "Amader page er giveaway te apni jitechen {prize}!", "Scratch card e {big} taka jitechen!"], False),
    ("bank_reward", ["{bank}: You won a Tk {amt} cashback in our card campaign.", "{mfs} campaign e apni {amt} taka bonus jitechen."], True),
]
LEGIT["personal"] += ["Sorry, wrong number.", "Ke bolchen? Mone hoy wrong number.", "Bhai {mfs} e {amt} taka dhar dite parbi? Kal ferot dibo.",
                      "Tomar account e {amt} pathalam, bajar korte.", "Ami vul kore tomake {amt} beshi pathaisi, pore adjust kore nibo.",
                      "Apu, OTP ta amar phone e ashche, ami nijei login korchi.", "Bhai, notun job e join korlam, dua koro."]
LEGIT["security"] += ["{mfs}: Please update your app from Google Play Store only.", "{telco}: Your SIM replacement was completed at our {area} center.",
                      "{mfs}: Never install apps from unknown links. Update only from Play Store.", "{bank}: Your new card has been dispatched. Activate it in the app."]
LEGIT["bill"] += ["{util}: Your payment of Tk {amt} failed. Please retry from the app or visit a payment point.",
                  "{telco}: Your auto-renewal failed due to low balance. Recharge to continue."]
LEGIT["service"] += ["{employer}: Thank you for applying. Interview on {date} at {area} office. No fees are charged at any stage.",
                     "{courier}: Rider could not reach you. We will try again tomorrow.", "{shop}: You returned item {oid}. Refund in 5-7 days."]
PROMO += ["{mfs} e {shop} payment korle {amt} taka cashback, offer {date} porjonto.", "Giveaway: like and share our page, winners announced Friday!",
          "Trading course: learn stock market basics, batch starts {date}. Fee Tk {fee}.", "{bank} personal loan at 9% interest. Visit nearest branch."]

HOOKS["job"] += [
    ("abroad_fee", ["Saudi work visa available, processing cost Tk {big}. 100% guaranteed.", "Dubai job, salary {big}, visa khoroch {big} taka.",
                    "Romania work permit, total cost Tk {big}, guaranteed job.", "মালয়েশিয়া ভিসা, খরচ {big} টাকা, চাকরি নিশ্চিত।"], False),
]
REQUEST_MIX["job"] += [("contact", 0.8)]