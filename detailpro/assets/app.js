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

if (bookingForm) {
  bookingForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const data = new FormData(bookingForm);
    const lines = [
      'Заявка с сайта DetailPro',
      `Имя: ${data.get('name')}`,
      `Контакт: ${data.get('contact')}`,
      `Автомобиль: ${data.get('car')}`,
      `Расчёт: ${data.get('estimate') || 'не выбран'}`,
      `Комментарий: ${data.get('comment') || '—'}`
    ];
    const message = lines.join('\n');
    const copied = await copyWithFallback(message);

    formStatus.textContent = copied
      ? 'Текст заявки скопирован. Откройте Telegram и вставьте сообщение.'
      : `Не удалось скопировать автоматически. Скопируйте текст вручную:\n${message}`;

    window.open('https://t.me/detailpro_demo', '_blank', 'noopener');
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
