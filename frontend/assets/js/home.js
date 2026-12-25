import { api, session } from './api.js';
import { i18n } from './i18n.js';
import { icon } from './icons.js';

const bn = i18n.lang === 'bn';
const t = (bangla, english) => bn ? bangla : english;
const serviceUrl = page => session.isAuthenticated || page === 'verify.html' ? page : 'login.html?next=' + encodeURIComponent(page);
const services = [
  ['pulse','triage',t('উপসর্গ যাচাই','Check symptoms'),t('কী সমস্যা হচ্ছে লিখুন বা বলুন। কত দ্রুত সাহায্য নেওয়া দরকার, সে বিষয়ে প্রাথমিক নির্দেশনা পান।','Describe how you feel and get guidance on how urgently to seek care.')],
  ['doctor','doctors',t('ডাক্তার খুঁজুন','Find a doctor'),t('এলাকা ও বিশেষজ্ঞের ধরন বেছে নিয়ে চিকিৎসকের প্রোফাইল ও সময়সূচি দেখুন।','Browse doctors by location and specialty, then check their profiles and schedules.')],
  ['hospital','hospitals',t('হাসপাতাল খুঁজুন','Find a hospital'),t('কাছের হাসপাতালের ঠিকানা, ফোন নম্বর এবং শয্যা ও সেবার তথ্য দেখুন।','Find nearby facilities, phone numbers and reported bed availability.')],
  ['pill','pharmacy',t('ওষুধ খুঁজুন','Find medicine'),t('ওষুধের নাম দিয়ে খুঁজুন। দাম ও মজুদ নিশ্চিত করতে ফার্মেসিতে ফোন করুন।','Search by medicine name and call the pharmacy to confirm stock and price.')],
  ['verify','verify',t('প্রেসক্রিপশন যাচাই','Verify a prescription'),t('স্বাস্থ্যসেতু থেকে দেওয়া প্রেসক্রিপশনের তথ্য মিলিয়ে দেখুন।','Check the details of a prescription issued through SasthoSetu.')],
  ['records','records',t('স্বাস্থ্য রেকর্ড','Health records'),t('আগের চিকিৎসা ও প্রেসক্রিপশনের তথ্য নিজের অ্যাকাউন্টে দেখুন।','Review previous consultations and prescriptions in your account.')],
];
const steps = [
  [t('অ্যাকাউন্টে প্রবেশ করুন','Sign in'), t('প্রথমবার হলে অ্যাকাউন্ট খুলুন। মেনু থেকে বাংলা বা ইংরেজি বেছে নিন।','Create an account on your first visit. Choose Bangla or English in the menu.')],
  [t('সমস্যা জানান','Describe your symptoms'),t('উপসর্গ যাচাই খুলে কী হচ্ছে ও কতদিন ধরে হচ্ছে লিখুন। চাইলে মাইক্রোফোন ব্যবহার করুন।','Open Check symptoms. Type or say what you are experiencing and when it started.')],
  [t('পরবর্তী ধাপ দেখুন','Review your options'),t('জরুরিতার নির্দেশনা পড়ুন। প্রয়োজন অনুযায়ী নিজের এলাকার ডাক্তার বা হাসপাতাল খুঁজুন।','Read the urgency guidance, then find a nearby doctor or hospital as needed.')],
  [t('ফোনে নিশ্চিত করুন','Call ahead'),t('যাওয়ার আগে প্রতিষ্ঠানে ফোন করে সময়, শয্যা বা প্রয়োজনীয় সেবা পাওয়া যাবে কি না জেনে নিন।','Confirm opening hours, available beds and the services you need before travelling.')],
];
// Editorial selections, newest publication first. Dates refer to the source.
const news = [
  {
    date: '2026-12-21', source: 'WHO Bangladesh', symbol: 'doctor',
    category: t('স্বাস্থ্যসেবা', 'Health services'),
    title: t('২০৪০ সালে বাংলাদেশে কত স্বাস্থ্যকর্মী প্রয়োজন হবে?', 'How many health workers will Bangladesh need by 2040?'),
    summary: t('চিকিৎসক, নার্স ও মিডওয়াইফের ভবিষ্যৎ চাহিদা নিয়ে প্রাক্কলন তৈরি করেছে স্বাস্থ্য শিক্ষা অধিদপ্তর। প্রতিবেদনে গ্রামে স্বাস্থ্যকর্মী নিয়োগ ও ধরে রাখার ওপর গুরুত্ব দেওয়া হয়েছে।', 'Bangladesh’s Directorate General of Medical Education projected future demand for doctors, nurses and midwives. The report highlights recruitment and retention in rural areas.'),
    url: 'https://www.who.int/bangladesh/news/detail/21-12-2026-new-projections-reveal-bangladesh-s-health-workforce-needs-to-2040',
  },
  {
    date: '2026-12-17', source: 'WHO South-East Asia', symbol: 'pulse',
    category: t('জনস্বাস্থ্য', 'Public health'),
    title: t('বাংলাদেশে এক সপ্তাহে সন্দেহভাজন ডেঙ্গু রোগীর সংখ্যা কমেছে ২০%', 'Suspected dengue cases in Bangladesh fell 20% in one week'),
    summary: t('২০২৬ সালের ৫০তম সপ্তাহে বাংলাদেশে ৪,৫৭৯ জন সন্দেহভাজন ডেঙ্গু রোগীর তথ্য নথিভুক্ত হয়। আগের সপ্তাহে এই সংখ্যা ছিল ৫,৭৩৫।', 'Bangladesh reported 4,579 suspected dengue cases in week 50 of 2026, down from 5,735 in the previous week.'),
    url: 'https://cdn.who.int/media/docs/default-source/searo/whe/wherepib/2026_25_searo_epi_bulletin.pdf#page=13',
  },
  {
    date: '2026-10-25', source: 'WHO Bangladesh', symbol: 'pill',
    category: t('ওষুধ', 'Medicines'),
    title: t('১৬টি সরকারি স্বাস্থ্যকেন্দ্রে ওষুধ সরবরাহের ব্যবস্থা পর্যালোচনা', 'Medicine supply reviewed at 16 public health facilities'),
    summary: t('প্রয়োজনীয় ওষুধের সরবরাহে কোথায় ঘাটতি হচ্ছে তা জানতে স্বাস্থ্য অধিদপ্তর ওষুধ সংরক্ষণ, মজুদের হিসাব ও ডিজিটাল ব্যবস্থাপনা পর্যালোচনা করেছে।', 'The health directorate reviewed storage, stock records and digital systems to identify gaps in the supply of essential medicines.'),
    url: 'https://www.who.int/bangladesh/news/detail/25-10-2026-bangladesh-moves-to-strengthen-medicine-supply-chains-and-improve-access-to-essential-medicines',
  },
  {
    date: '2026-04-05', source: 'UNICEF Bangladesh', symbol: 'verify',
    category: t('টিকাদান', 'Immunisation'),
    title: t('৩০ উপজেলায় হাম ও রুবেলার জরুরি টিকাদান যেভাবে শুরু হয়েছিল', 'How the emergency measles and rubella campaign began in 30 upazilas'),
    summary: t('এপ্রিলে শুরু হওয়া অভিযানের প্রথম ধাপে ১৮টি জেলার ১২ লাখের বেশি শিশুকে টিকা দেওয়ার লক্ষ্য ছিল। ইউনিসেফের প্রতিবেদনে ওই ধাপের বিস্তারিত রয়েছে।', 'The April campaign initially aimed to reach more than 1.2 million children across 18 districts. UNICEF explains the first phase.'),
    url: 'https://www.unicef.org/bangladesh/en/press-releases/bangladesh-launches-emergency-measles-rubella-campaign-unicef-who-and-gavi-protect',
  },
];
const publicationDate = new Intl.DateTimeFormat(bn ? 'bn-BD' : 'en-GB', {
  day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC',
});
document.getElementById('homeSections').innerHTML = `
<section id="features" class="public-block container">
  <div class="public-heading">
    <span>${t('আমাদের সেবা','What we do')}</span>
    <h2>${t('কীভাবে সাহায্য করতে পারি?','How can we help you?')}</h2>
  </div>
  <div class="service-list">${services.map(([symbol,page,title,desc])=>`
    <a class="service-item" href="${serviceUrl(page+'.html')}">
      <div><span>${icon(symbol)}</span>${icon('arrow')}</div>
      <h3>${title}</h3><p>${desc}</p>
    </a>`).join('')}
  </div>
</section>
<section id="how" class="public-block public-tint">
  <div class="container public-split">
    <div class="guide-photo"><img loading="lazy" src="assets/images/home-voice.jpg" alt=""></div>
    <div>
      <div class="public-heading"><span>${t('ব্যবহারবিধি','How it works')}</span>
      <h2>${t('চার ধাপে শুরু করুন','Get started in four steps')}</h2></div>
      <ol class="guide-steps">${steps.map(([title,desc],i)=>`
        <li><span aria-hidden="true">${bn?'১২৩৪'[i]:i+1}</span><div><h3>${title}</h3><p>${desc}</p></div></li>`).join('')}</ol>
      <a class="public-link" href="tel:999">${t('জরুরি অবস্থায় সরাসরি ৯৯৯-এ কল করুন','In an emergency, call 999 directly')} ↗</a>
    </div>
  </div>
</section>
<section id="updates" class="public-block container">
  <div class="public-heading">
    <span>${t('বাংলাদেশ', 'Bangladesh')}</span>
    <h2>${t('স্বাস্থ্য সংবাদ', 'Health news')}</h2>
  </div>
  <div class="health-news">${news.map(item => `
    <article>
      <div class="news-meta">
        <strong>${icon(item.symbol)} ${item.category}</strong>
        <time datetime="${item.date}">${publicationDate.format(new Date(item.date))}</time>
      </div>
      <h3>${item.title}</h3>
      <p>${item.summary}</p>
      <a href="${item.url}" target="_blank" rel="noopener noreferrer" aria-label="${item.title} — ${item.source}">
        <span>${item.source}</span>
        <strong>${t('মূল প্রতিবেদন', 'Read source')} ↗</strong>
      </a>
    </article>`).join('')}
  </div>
</section>
<section id="contact" class="public-block">
  <div class="container public-split">
      <div class="public-heading"><span>${t('যোগাযোগ','Contact us')}</span>
        <h2>${t('আমাদের লিখুন','Get in touch')}</h2>
        <p>${t('অ্যাপ নিয়ে প্রশ্ন, মতামত বা আপনার প্রতিষ্ঠানের সঙ্গে কাজ করার প্রস্তাব জানাতে আমাদের লিখুন।','Send us your questions, feedback or ideas for working together.')}</p>
      </div>
    <form id="contactForm" class="contact-form">
      <label>${t('আপনার নাম','Name')}<input class="input" name="name" autocomplete="name" maxlength="100" required></label>
      <label>${t('ইমেইল ঠিকানা','Email address')}<input class="input" type="email" name="email" autocomplete="email" maxlength="254" required></label>
      <label>${t('বার্তা','Message')}<textarea class="textarea" name="message" rows="4" maxlength="1500" required></textarea></label>
      <small>${t('এখানে ব্যক্তিগত চিকিৎসার তথ্য দেবেন না। জরুরি সহায়তার জন্য ৯৯৯-এ কল করুন।','Please leave out personal medical details. For emergency help, call 999.')}</small>
      <button class="btn btn-primary">${t('বার্তা পাঠান','Send message')} ${icon('arrow')}</button>
      <div role="status"></div>
    </form>
  </div>
</section>`;

// Fragment targets are inserted after the page shell loads.
if (['#contact', '#how', '#features', '#updates'].includes(location.hash)) {
  document.getElementById(location.hash.slice(1)).scrollIntoView();
}
const form = document.getElementById('contactForm');
const status = form.querySelector('[role=status]');
form.addEventListener('input', () => status.replaceChildren());
form.addEventListener('submit', async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(form));
  if (!data.name.trim() || !data.message.trim()) {
    status.textContent = t('নাম ও বার্তা লিখুন।','Enter your name and message.');
    return;
  }
  const button = form.querySelector('button');
  button.disabled = true;
  form.querySelectorAll('input, textarea').forEach(field => field.readOnly = true);
  status.textContent = t('পাঠানো হচ্ছে…','Sending…');
  try {
    const response = await api.post('/contact', data, {auth:false});
    if (!response?.sent) throw new Error();
    form.reset();
    status.textContent = t('ধন্যবাদ। আপনার বার্তা পাঠানো হয়েছে।','Thank you. Your message was sent.');
  } catch (error) {
    const draft = document.createElement('a');
    draft.href = 'mailto:info@sasthosetu.org?subject=SasthoSetu&body=' + encodeURIComponent(data.message+'\n\n'+data.name+'\n'+data.email);
    draft.textContent = t('ইমেইল অ্যাপে খসড়া খুলুন','Open a draft in your email app');
    status.replaceChildren(error.status === 429 ? t('একটু পরে আবার চেষ্টা করুন। ','Try again shortly. ') :
      t('সরাসরি পাঠানো যায়নি। ','Could not send directly. '), draft);
  } finally {
    button.disabled = false;
    form.querySelectorAll('input, textarea').forEach(field => field.readOnly = false);
  }
});
