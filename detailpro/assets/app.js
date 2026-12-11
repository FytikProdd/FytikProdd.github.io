const prices = {
  wash: { label: 'Детейлинг-мойка', base: 60 },
  interior: { label: 'Химчистка салона', base: 300 },
  polishing: { label: 'Полировка кузова', base: 300 },
  ceramic: { label: 'Керамическое покрытие', base: 450 },
  ppf: { label: 'Оклейка PPF', base: 1700 },
  presale: { label: 'Подготовка к продаже', base: 390 },
  soundproof: { label: 'Шумоизоляция', base: 950 }
};

const classMultipliers = {
  compact: { label: 'компакт', multiplier: 1 },
  sedan: { label: 'седан', multiplier: 1.18 },
  suv: { label: 'кроссовер / минивэн', multiplier: 1.38 }
};

const extras = {
  wax: { label: 'быстрый воск или силант', price: 35 },
  glass: { label: 'полировка стёкол', price: 70 },
  engine: { label: 'мойка подкапотного пространства', price: 55 }
};

const calculator = document.querySelector('#price-calculator');
const serviceSelect = document.querySelector('#service');
const estimateNode = document.querySelector('#estimate');
const estimateNote = document.querySelector('#estimate-note');
const hiddenEstimate = document.querySelector('#hidden-estimate');
const selectedEstimate = document.querySelector('#selected-estimate');
const bookingForm = document.querySelector('#booking');
const formStatus = document.querySelector('#form-status');
const header = document.querySelector('[data-header]');

if (bookingForm) {
  bookingForm.removeAttribute('inert');
}

function setBookingEstimate(value) {
  hiddenEstimate.value = value;
  selectedEstimate.textContent = value ? `Выбрано: ${value}` : '';
  selectedEstimate.hidden = !value;
}

function roundPrice(value, minimum = 0) {
  return Math.max(minimum, Math.round(value / 10) * 10);
}

function currentCalculation() {
  const service = prices[serviceSelect.value];
  const checkedClass = calculator.querySelector('input[name="carClass"]:checked');
  const carClass = classMultipliers[checkedClass.value];
  const selectedExtras = [...calculator.querySelectorAll('input[type="checkbox"]:checked')]
    .map((input) => extras[input.value]);

  let total = service.base * carClass.multiplier;
  if (serviceSelect.value === 'wash' || serviceSelect.value === 'interior') {
    total = service.base * (carClass.multiplier > 1.2 ? 1.2 : carClass.multiplier);
  }
  total += selectedExtras.reduce((sum, item) => sum + item.price, 0);

  return {
    service,
    carClass,
    selectedExtras,
    total: roundPrice(total, service.base)
  };
}

function updateEstimate(shouldSave = true) {
  const result = currentCalculation();
  const extraText = result.selectedExtras.length
    ? ` Дополнительно: ${result.selectedExtras.map((item) => item.label).join(', ')}.`
    : '';

  estimateNode.textContent = `от ${result.total} BYN`;
  estimateNote.textContent = `${result.service.label}, ${result.carClass.label}.${extraText} Точная цена — после оценки автомобиля.`;

  if (shouldSave) {
    setBookingEstimate(`${result.service.label}; класс: ${result.carClass.label}; ориентир: от ${result.total} BYN.${extraText}`);
  }
}

if (calculator) {
  calculator.addEventListener('input', () => updateEstimate());
  calculator.addEventListener('change', () => updateEstimate());
  updateEstimate(false);
}

document.querySelectorAll('[data-select-service]').forEach((button) => {
  button.addEventListener('click', () => {
    serviceSelect.value = button.dataset.selectService;
    updateEstimate();
    document.querySelector('#calculator').scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
});

const calculatorCta = document.querySelector('#calculator-cta');
if (calculatorCta) {
  calculatorCta.addEventListener('click', () => updateEstimate());
}

document.querySelectorAll('[data-package]').forEach((button) => {
  button.addEventListener('click', () => {
    setBookingEstimate(`Пакет: ${button.dataset.package}; ориентир: ${button.dataset.packagePrice}.`);
  });
});

function updateHeader() {
  header.classList.toggle('is-scrolled', window.scrollY > 8);
}

window.addEventListener('scroll', updateHeader, { passive: true });
updateHeader();

function copyWithFallback(text) {
  const fallbackCopy = () => {
    const helper = document.createElement('textarea');
    helper.value = text;
    helper.setAttribute('readonly', '');
    helper.style.position = 'fixed';
    helper.style.opacity = '0';
    document.body.appendChild(helper);
    helper.select();
    let copied = false;
    try {
      copied = document.execCommand('copy');
    } catch (error) {
      copied = false;
    }
    helper.remove();
    return copied;
  };

  if (fallbackCopy()) {
    return Promise.resolve(true);
  }

  if (!navigator.clipboard || !window.isSecureContext) {
    return Promise.resolve(false);
  }

  return Promise.race([
    navigator.clipboard.writeText(text).then(() => true).catch(() => false),
    new Promise((resolve) => setTimeout(() => resolve(false), 900))
  ]);
}

function setTelegramFallbackStatus(copied, message, telegramUrl) {
  formStatus.textContent = copied
    ? 'Текст заявки скопирован. Откройте Telegram и вставьте сообщение.'
    : `Не удалось скопировать автоматически. Скопируйте текст вручную:\n${message}`;
  formStatus.append(document.createTextNode('\n'));
  const link = document.createElement('a');
  link.href = telegramUrl;
  link.target = '_blank';
  link.rel = 'noopener';
  link.textContent = 'Открыть Telegram';
  formStatus.append(link);
}

async function postLead(endpoint, payload) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: controller.signal
    });
    if (!response.ok) {
      throw new Error(`Lead endpoint returned ${response.status}`);
    }
    const result = await response.json().catch(() => null);
    if (!result || result.ok !== true) {
      throw new Error('Lead endpoint did not confirm delivery');
    }
  } finally {
    window.clearTimeout(timeout);
  }
}

if (bookingForm) {
  bookingForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submitButton = bookingForm.querySelector('button[type="submit"]');
    const data = new FormData(bookingForm);
    const payload = {
      name: data.get('name') || '',
      contact: data.get('contact') || '',
      car: data.get('car') || '',
      estimate: data.get('estimate') || '',
      comment: data.get('comment') || '',
      website: data.get('website') || '',
      page: window.location.origin + window.location.pathname
    };
    const lines = [
      'Заявка с сайта DetailPro',
      `Имя: ${payload.name}`,
      `Контакт: ${payload.contact}`,
      `Автомобиль: ${payload.car}`,
      `Расчёт: ${payload.estimate || 'не выбран'}`,
      `Комментарий: ${payload.comment || '—'}`
    ];
    const message = lines.join('\n');
    const leadEndpoint = bookingForm.dataset.leadEndpoint;

    submitButton.disabled = true;
    try {
      if (leadEndpoint) {
        formStatus.textContent = 'Отправляем заявку…';
        try {
          await postLead(leadEndpoint, payload);
          formStatus.textContent = 'Заявка отправлена. Студия свяжется с вами для подтверждения времени.';
          bookingForm.reset();
          setBookingEstimate('');
          return;
        } catch (error) {
          formStatus.textContent = 'Не удалось отправить заявку автоматически. Подготовим текст для Telegram.';
        }
      }

      const telegramUrl = 'https://t.me/detailpro_demo';
      const copied = await copyWithFallback(message);
      setTelegramFallbackStatus(copied, message, telegramUrl);

      window.open(telegramUrl, '_blank', 'noopener');
    } finally {
      submitButton.disabled = false;
    }
  });
}

document.querySelectorAll('.faq-list details').forEach((details) => {
  details.addEventListener('toggle', () => {
    if (!details.open) return;
    document.querySelectorAll('.faq-list details[open]').forEach((other) => {
      if (other !== details) other.removeAttribute('open');
    });
  });
});
