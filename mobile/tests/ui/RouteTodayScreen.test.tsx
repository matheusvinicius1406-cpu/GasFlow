import React from "react";
import { render } from "@testing-library/react-native";

import RouteTodayScreen from "../../src/screens/RouteTodayScreen";

const DELIVERIES = [
  { delivery_id: "d1", customer_name: "Maria", address: "Rua A, 10", status: "EN_ROUTE" },
  { delivery_id: "d2", customer_name: "João", address: "Rua B, 20", status: "DELIVERED" },
];

describe("RouteTodayScreen — acessibilidade", () => {
  it("barra de progresso tem rótulo e valor em texto", () => {
    const { getByLabelText, getByRole } = render(
      <RouteTodayScreen
        deliveries={DELIVERIES}
        onStartRoute={jest.fn()}
        onOpenDelivery={jest.fn()}
        onToggleAvailability={jest.fn()}
        connectionMode="lan"
        lastUpdatedAt={Date.now()}
      />,
    );

    const bar = getByLabelText("Progresso das entregas de hoje");
    expect(bar.props.accessibilityRole).toBe("progressbar");
    expect(bar.props.accessibilityValue).toMatchObject({ min: 0, max: 100, now: 50, text: "50%" });
    expect(getByRole("progressbar")).toBeTruthy();
  });

  it("avatar, disponibilidade e ações têm rótulos acessíveis", () => {
    const { getByLabelText, getByTestId } = render(
      <RouteTodayScreen
        deliveries={DELIVERIES}
        driverName="Maria Silva"
        onStartRoute={jest.fn()}
        onOpenDelivery={jest.fn()}
        onToggleAvailability={jest.fn()}
        onRetry={jest.fn()}
        connectionMode="lan"
        lastUpdatedAt={Date.now()}
        availability="AVAILABLE"
      />,
    );

    expect(getByLabelText("Abrir perfil").props.accessibilityRole).toBe("button");
    const availability = getByTestId("toggle-availability");
    expect(availability.props.accessibilityRole).toBe("button");
    expect(availability.props.accessibilityLabel.length).toBeGreaterThan(0);
    expect(availability.props.accessibilityState).toMatchObject({ disabled: false, busy: false });
    expect(getByLabelText("Consultar novamente as entregas do dia")).toBeTruthy();
    expect(getByLabelText("Abrir entrega de Maria")).toBeTruthy();
  });

  it("enquanto carrega não mostra barra de progresso nem contadores falsos", () => {
    const { queryByLabelText } = render(
      <RouteTodayScreen
        deliveries={[]}
        loading
        onStartRoute={jest.fn()}
        onOpenDelivery={jest.fn()}
        onToggleAvailability={jest.fn()}
        connectionMode="lan"
      />,
    );
    expect(queryByLabelText("Progresso das entregas de hoje")).toBeNull();
  });
});
