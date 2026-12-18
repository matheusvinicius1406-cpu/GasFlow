require("@testing-library/react-native/extend-expect");

// O app sempre roda dentro do SafeAreaProvider; nos testes de tela usamos
// insets fixos equivalentes a um S10 (393 dp de largura).
jest.mock("react-native-safe-area-context", () => {
  const React = require("react");
  const insets = { top: 24, right: 0, bottom: 16, left: 0 };
  const frame = { x: 0, y: 0, width: 393, height: 831 };
  return {
    SafeAreaProvider: ({ children }) => React.createElement(React.Fragment, null, children),
    SafeAreaView: ({ children }) => React.createElement(React.Fragment, null, children),
    SafeAreaContext: React.createContext(insets),
    useSafeAreaInsets: () => insets,
    useSafeAreaFrame: () => frame,
    initialWindowMetrics: { insets, frame },
  };
});
