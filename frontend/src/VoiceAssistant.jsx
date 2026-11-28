import { useEffect, useRef, useState } from "react";
import { apiUrl } from "./api.js";

const LANGUAGES = [
  { value: "en-IN", label: "English (India)" },
  { value: "hi-IN", label: "Hindi" },
  { value: "kn-IN", label: "Kannada" },
];

const STATE_LABELS = {
  idle: "Ready",
  listening: "Listening",
  processing: "Checking maintenance records",
  speaking: "Speaking response",
  error: "Needs attention",
};

function getRecognitionError(error) {
  switch (error) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone access was denied. Allow microphone access in your browser settings, then try again.";
    case "no-speech":
      return "No speech was detected. Move closer to the microphone and try again.";
    case "audio-capture":
      return "No microphone was found. Connect a microphone or enter your request below.";
    case "network":
      return "Speech recognition could not connect. Check your connection or enter your request below.";
    case "language-not-supported":
      return "Speech recognition does not support this language in your browser. Choose another language or type your request.";
    case "aborted":
      return "Speech recognition stopped. Try again or enter your request below.";
    default:
      return "The speech was unclear. Reduce background noise, try again, or enter your request below.";
  }
}

async function getApiError(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
  } catch {
    return "VoiceOps returned an unreadable error response.";
  }
  return "VoiceOps could not process that request.";
}

function MicrophoneIcon() {
  return (
    <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <rect x="9" y="2" width="6" height="12" rx="3" />
      <path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8" />
    </svg>
  );
}

function SpeakerIcon({ muted }) {
  return (
    <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d="M11 5 6 9H3v6h3l5 4V5Z" />
      {muted ? <path d="m17 9 5 6m0-6-5 6" /> : <><path d="M15.5 8.5a5 5 0 0 1 0 7" /><path d="M18.5 5.5a9 9 0 0 1 0 13" /></>}
    </svg>
  );
}

function VoiceAssistant({ technician, sessionToken }) {
  const [language, setLanguage] = useState("en-IN");
  const [voiceState, setVoiceStateValue] = useState("idle");
  const [isRequestingPermission, setIsRequestingPermission] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [interimTranscript, setInterimTranscript] = useState("");
  const [transcriptOrigin, setTranscriptOrigin] = useState("text");
  const [lastSubmitted, setLastSubmitted] = useState("");
  const [assistantResponse, setAssistantResponse] = useState("");
  const [errorMessage, setErrorMessage] = useState("");
  const [errorType, setErrorType] = useState("");
  const [muted, setMuted] = useState(false);
  const voiceStateRef = useRef("idle");
  const mutedRef = useRef(false);
  const recognitionRef = useRef(null);
  const recognitionActiveRef = useRef(false);
  const cancellationRequestedRef = useRef(false);
  const finalResultReceivedRef = useRef(false);
  const mountedRef = useRef(false);
  const speechUtteranceRef = useRef(null);

  function setVoiceState(nextState) {
    voiceStateRef.current = nextState;
    if (mountedRef.current) setVoiceStateValue(nextState);
  }

  function clearError() {
    setErrorMessage("");
    setErrorType("");
  }

  function cancelSpeech() {
    if (typeof window !== "undefined" && window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    speechUtteranceRef.current = null;
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const recognition = recognitionRef.current;
      if (recognition) {
        recognition.onstart = null;
        recognition.onresult = null;
        recognition.onerror = null;
        recognition.onend = null;
        try {
          recognition.abort();
        } catch {
          recognitionRef.current = null;
        }
      }
      if (typeof window !== "undefined" && window.speechSynthesis) {
        window.speechSynthesis.cancel();
      }
      speechUtteranceRef.current = null;
    };
  }, []);

  function cancelRecognition() {
    const recognition = recognitionRef.current;
    if (!recognition || !recognitionActiveRef.current) return;

    cancellationRequestedRef.current = true;
    setIsRequestingPermission(false);
    setIsStopping(true);
    setInterimTranscript("");
    setVoiceState("idle");
    try {
      recognition.abort();
    } catch {
      recognitionActiveRef.current = false;
      recognitionRef.current = null;
      setIsStopping(false);
    }
  }

  function startRecognition() {
    if (recognitionActiveRef.current || voiceStateRef.current === "processing" || voiceStateRef.current === "speaking") {
      return;
    }

    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      setErrorMessage("Speech recognition is not supported in this browser. You can still type your request below.");
      setErrorType("unsupported");
      setVoiceState("error");
      return;
    }

    clearError();
    setTranscript("");
    setInterimTranscript("");
    setAssistantResponse("");
    setLastSubmitted("");
    setTranscriptOrigin("speech");
    cancellationRequestedRef.current = false;
    finalResultReceivedRef.current = false;

    const recognition = new Recognition();
    recognition.lang = language;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognitionRef.current = recognition;
    recognitionActiveRef.current = true;
    setIsRequestingPermission(true);

    recognition.onstart = () => {
      if (!mountedRef.current || cancellationRequestedRef.current) return;
      setIsRequestingPermission(false);
      setVoiceState("listening");
    };

    recognition.onresult = (event) => {
      if (!mountedRef.current) return;
      let finalText = "";
      let interimText = "";
      let confidence = null;
      for (let index = 0; index < event.results.length; index += 1) {
        const result = event.results[index];
        const alternative = result[0];
        if (!alternative) continue;
        if (result.isFinal) {
          finalText += `${alternative.transcript} `;
          if (typeof alternative.confidence === "number") confidence = alternative.confidence;
        } else {
          interimText += `${alternative.transcript} `;
        }
      }
      setInterimTranscript(interimText.trim());
      if (!finalText.trim()) return;

      const recognizedText = finalText.trim();
      finalResultReceivedRef.current = true;
      setTranscript(recognizedText);
      setIsStopping(true);
      if (confidence !== null && confidence > 0 && confidence < 0.2) {
        setErrorMessage("That sounded unclear. Correct the transcript below or try speaking again in a quieter place.");
        setErrorType("recognition");
        setVoiceState("error");
      } else {
        clearError();
        setVoiceState("idle");
      }
    };

    recognition.onerror = (event) => {
      if (!mountedRef.current || (event.error === "aborted" && cancellationRequestedRef.current)) return;
      setIsRequestingPermission(false);
      setErrorMessage(getRecognitionError(event.error));
      setErrorType("recognition");
      setVoiceState("error");
    };

    recognition.onend = () => {
      recognitionActiveRef.current = false;
      if (recognitionRef.current === recognition) recognitionRef.current = null;
      if (!mountedRef.current) return;
      setIsRequestingPermission(false);
      setIsStopping(false);
      if (cancellationRequestedRef.current) {
        cancellationRequestedRef.current = false;
        return;
      }
      if (voiceStateRef.current === "listening" && !finalResultReceivedRef.current) {
        setErrorMessage("No clear speech was detected. Reduce background noise and try again, or type your request.");
        setErrorType("recognition");
        setVoiceState("error");
      } else if (voiceStateRef.current === "listening") {
        setVoiceState("idle");
      }
    };

    try {
      recognition.start();
    } catch (error) {
      recognitionActiveRef.current = false;
      recognitionRef.current = null;
      setIsRequestingPermission(false);
      setErrorMessage(error.name === "NotAllowedError"
        ? getRecognitionError("not-allowed")
        : "The microphone could not be started. Check browser permissions and try again.");
      setErrorType("recognition");
      setVoiceState("error");
    }
  }

  function speakResponse(response) {
    if (mutedRef.current || !response) return;
    if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
      setErrorMessage("Speech playback is not supported in this browser. The response is available as text.");
      setErrorType("speech-unsupported");
      setVoiceState("error");
      return;
    }

    cancelSpeech();
    const utterance = new window.SpeechSynthesisUtterance(response);
    utterance.lang = language;
    utterance.onend = () => {
      if (!mountedRef.current || speechUtteranceRef.current !== utterance) return;
      speechUtteranceRef.current = null;
      if (voiceStateRef.current === "speaking") setVoiceState("idle");
    };
    utterance.onerror = (event) => {
      if (!mountedRef.current || speechUtteranceRef.current !== utterance || event.error === "canceled") return;
      speechUtteranceRef.current = null;
      setErrorMessage("Voice playback failed. You can read the response or try playing it again.");
      setErrorType("speech");
      setVoiceState("error");
    };
    speechUtteranceRef.current = utterance;
    clearError();
    setVoiceState("speaking");
    try {
      window.speechSynthesis.speak(utterance);
    } catch {
      speechUtteranceRef.current = null;
      setErrorMessage("Voice playback failed. You can read the response or try playing it again.");
      setErrorType("speech");
      setVoiceState("error");
    }
  }

  async function submitRequest(event) {
    event?.preventDefault();
    const requestText = transcript.trim();
    if (!requestText) {
      setErrorMessage("Enter or say a request before submitting.");
      setErrorType("input");
      setVoiceState("error");
      return;
    }
    if (
      recognitionActiveRef.current
      || voiceStateRef.current === "processing"
      || voiceStateRef.current === "speaking"
    ) return;

    cancelSpeech();
    clearError();
    setAssistantResponse("");
    setLastSubmitted(requestText);
    setVoiceState("processing");
    try {
      const response = await fetch(apiUrl("/api/interpret"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {}),
        },
        body: JSON.stringify({ text: requestText, technician }),
      });
      if (!response.ok) throw new Error(await getApiError(response));
      const result = await response.json();
      if (typeof result.response !== "string" || !result.response.trim()) {
        throw new Error("VoiceOps returned an empty response. Please try again.");
      }
      if (!mountedRef.current) return;
      setAssistantResponse(result.response);
      if (mutedRef.current) {
        setVoiceState("idle");
      } else {
        speakResponse(result.response);
      }
    } catch (error) {
      if (!mountedRef.current) return;
      setErrorMessage(error instanceof TypeError
        ? "VoiceOps could not reach the server. Check your connection and retry."
        : error.message || "VoiceOps could not process that request.");
      setErrorType("request");
      setVoiceState("error");
    }
  }

  function handleMicrophoneClick() {
    if (voiceState === "listening" || isRequestingPermission) {
      cancelRecognition();
      return;
    }
    startRecognition();
  }

  function handleMuteClick() {
    const nextMuted = !mutedRef.current;
    mutedRef.current = nextMuted;
    if (nextMuted && voiceStateRef.current === "speaking") {
      cancelSpeech();
      setVoiceState("idle");
    }
    setMuted(nextMuted);
  }

  function retry() {
    if (errorType === "request") {
      submitRequest();
    } else if (errorType === "speech" && assistantResponse) {
      speakResponse(assistantResponse);
    } else if (errorType === "recognition") {
      startRecognition();
    }
  }

  const isRecognitionSupported = Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);
  const isBusy = voiceState === "processing" || voiceState === "speaking" || isStopping;
  const canRetry = errorType === "request"
    || (errorType === "recognition" && isRecognitionSupported)
    || (errorType === "speech" && Boolean(assistantResponse));
  const microphoneLabel = isRequestingPermission
    ? "Cancel microphone request"
    : voiceState === "listening"
      ? "Cancel listening"
      : "Speak to VoiceOps";

  return (
    <section className="voice-assistant" aria-label="VoiceOps assistant">
      <div className="voice-assistant-heading">
        <div className="voice-assistant-intro">
          <div className="voice-orbit"><span /><span /><span /></div>
          <div>
            <h2>Talk to VoiceOps</h2>
            <p>Ask about tasks, availability, incidents, assignments, or approval status.</p>
          </div>
        </div>
        <button className="mute-button" type="button" onClick={handleMuteClick} aria-pressed={muted}>
          <SpeakerIcon muted={muted} />{muted ? "Unmute" : "Mute"}
        </button>
      </div>

      <div className={`voice-state state-${voiceState}${voiceState === "listening" ? " is-listening" : ""}`} role="status" aria-live="polite">
        <span className="voice-state-dot" />
        <strong>{isRequestingPermission ? "Requesting microphone permission" : isStopping ? "Stopping microphone" : STATE_LABELS[voiceState]}</strong>
        {voiceState === "listening" && <span className="listening-meter" aria-label="Microphone is listening"><i /><i /><i /><i /><i /></span>}
      </div>

      <div className="voice-controls">
        <button
          className={`speak-button voice-microphone${voiceState === "listening" ? " listening" : ""}`}
          type="button"
          onClick={handleMicrophoneClick}
          disabled={isBusy || isStopping}
        >
          <MicrophoneIcon />{microphoneLabel}
        </button>
        <label className="language-control" htmlFor="voice-language">Speech language
          <select id="voice-language" value={language} onChange={(event) => setLanguage(event.target.value)} disabled={voiceState === "listening" || isRequestingPermission}>
            {LANGUAGES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        </label>
      </div>

      {interimTranscript && (
        <div className="interim-transcript" aria-live="polite">
          <span>Hearing</span><em>{interimTranscript}</em>
        </div>
      )}

      {errorMessage && (
        <div className="voice-error" role="alert">
          <span>{errorMessage}</span>
          {canRetry && <button type="button" onClick={retry} disabled={isStopping || isRequestingPermission}>Try again</button>}
        </div>
      )}

      <form className="voice-request-form" onSubmit={submitRequest}>
        <label htmlFor="voice-transcript">{transcriptOrigin === "speech" ? "Recognized technician speech — edit before submitting" : "Type or correct your request"}</label>
        <textarea
          id="voice-transcript"
          rows="3"
          value={transcript}
          onChange={(event) => {
            setTranscript(event.target.value);
            setTranscriptOrigin("text");
            if (errorType === "input") clearError();
          }}
          placeholder="For example: What am I working on?"
          disabled={isBusy || voiceState === "listening" || isRequestingPermission}
        />
        <div className="voice-form-actions">
          <span>Hindi and Kannada recognition are best-effort; request understanding currently supports the listed English intents.</span>
          <button type="submit" className="request-button" disabled={isBusy || voiceState === "listening" || isRequestingPermission || !transcript.trim()}>
            {voiceState === "processing" ? "Checking…" : "Ask VoiceOps"}
          </button>
        </div>
      </form>

      {lastSubmitted && (
        <div className="conversation">
          <article className="conversation-message technician-message">
            <div className="conversation-label">YOU · {technician.toUpperCase()}</div>
            <p>{lastSubmitted}</p>
          </article>
          {assistantResponse && (
            <article className="conversation-message assistant-message" aria-live="polite">
              <div className="conversation-label">VOICEOPS</div>
              <p>{assistantResponse}</p>
              <button type="button" className="play-response" onClick={() => speakResponse(assistantResponse)} disabled={muted || isBusy || voiceState === "listening"}>
                <SpeakerIcon muted={false} />{voiceState === "speaking" ? "Speaking…" : "Play response"}
              </button>
            </article>
          )}
        </div>
      )}

      <div className="voice-examples">
        <span>Try saying</span>
        <span>“What am I working on?”</span>
        <span>“Who is available?”</span>
        <span>“There is a water leak on floor three. What should I do?”</span>
        <span>“Assign the water leak on floor three to Imran.”</span>
        <span>Then say “Yes, send it” or “No, cancel.”</span>
        <span>“What is the status of my request?”</span>
      </div>
    </section>
  );
}

export default VoiceAssistant;
