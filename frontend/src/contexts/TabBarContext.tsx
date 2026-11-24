import React, { createContext, useContext, useCallback, useRef } from 'react';
import { useSharedValue, withSpring, withTiming, SharedValue } from 'react-native-reanimated';

interface TabBarContextType {
  tabBarTranslateY: SharedValue<number>;
  showTabBar: () => void;
  hideTabBar: () => void;
  isVisible: React.MutableRefObject<boolean>;
}

const TabBarContext = createContext<TabBarContextType | undefined>(undefined);

export const TabBarProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const tabBarTranslateY = useSharedValue(0);
  const isVisible = useRef(true);

  const showTabBar = useCallback(() => {
    if (!isVisible.current) {
      tabBarTranslateY.value = withSpring(0, { damping: 18, stiffness: 140 });
      isVisible.current = true;
    }
  }, [tabBarTranslateY]);

  const hideTabBar = useCallback(() => {
    if (isVisible.current) {
      tabBarTranslateY.value = withSpring(150, { damping: 18, stiffness: 140 });
      isVisible.current = false;
    }
  }, [tabBarTranslateY]);

  return (
    <TabBarContext.Provider value={{ tabBarTranslateY, showTabBar, hideTabBar, isVisible }}>
      {children}
    </TabBarContext.Provider>
  );
};

export const useOptionalTabBar = () => {
  return useContext(TabBarContext);
};

export const useTabBar = () => {
  const context = useContext(TabBarContext);
  if (!context) {
    throw new Error('useTabBar must be used within a TabBarProvider');
  }
  return context;
};
