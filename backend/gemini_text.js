const { AsyncLocalStorage } = require('node:async_hooks');
const { channel } = require('node:diagnostics_channel');

const providerScope = new AsyncLocalStorage();
const observedRequests = new WeakMap();
const failedCalls = new WeakMap();

channel('undici:request:create').subscribe(({ request }) => {
  const call = providerScope.getStore();
  if (call && request.method === 'POST' &&
      (request.origin?.origin ?? request.origin) === 'https://generativelanguage.googleapis.com') {
    observedRequests.set(request, call);
  }
});
channel('undici:request:error').subscribe(({ request, error }) => {
  const call = observedRequests.get(request);
  if (call) call.error = error;
});
channel('undici:request:headers').subscribe(({ request, response }) => {
  const call = observedRequests.get(request);
  if (call) call.httpStatus = response.statusCode;
});

function providerTransportFor(error) {
  return failedCalls.get(error);
}

// Ortak SDK çağrısı; ayrıştırma, tekrar veya başka modele geçiş yapmaz.
async function generateTextWithUsage(genAI, modelName, prompts, { schema, maxOutputTokens, temperature = 0.7, topP }) {
  const model = genAI.getGenerativeModel({
    model: modelName,
    systemInstruction: prompts.system,
    generationConfig: {
      temperature,
      ...(topP === undefined ? {} : { topP }),
      maxOutputTokens,
      responseMimeType: 'application/json',
      responseSchema: schema,
    },
  });
  const transport = {};
  let result, text;
  try {
    result = await providerScope.run(transport, () => model.generateContent(prompts.user));
    text = result.response.text(); // Boşlukları/ham metni değiştirme.
  } catch (error) {
    // Bu SDK sürümü, fetch istisnasını sararken orijinal cause alanını kaybedebilir.
    if (error instanceof Error && (transport.error || transport.httpStatus)) {
      failedCalls.set(error, transport);
    }
    throw error;
  }
  let promptTokens = null, outputTokens = null;
  try {
    const usage = result.response.usageMetadata;
    if (Number.isSafeInteger(usage?.promptTokenCount) && usage.promptTokenCount >= 0) promptTokens = usage.promptTokenCount;
    if (Number.isSafeInteger(usage?.candidatesTokenCount) && usage.candidatesTokenCount >= 0) outputTokens = usage.candidatesTokenCount;
  } catch (_) { /* Ölçüm okunamazsa metin yanıtı korunur. */ }
  return { text, usage: { promptTokens, outputTokens } };
}
// Eski 26 sahne yolu ve mevcut tüketicilerin metin sözleşmesi korunur.
async function generateText(...args) { return (await generateTextWithUsage(...args)).text; }
module.exports = { generateText, generateTextWithUsage, providerTransportFor };
