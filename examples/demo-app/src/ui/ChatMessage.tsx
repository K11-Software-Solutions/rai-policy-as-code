import { AIDisclosure } from "./AIDisclosure";

export function ChatMessage({ aiResponse }: { aiResponse: string }) {
  return (
    <div className="bubble">
      {aiResponse}
      <AIDisclosure text="AI-generated answer. Check important details with our support team." />
    </div>
  );
}
